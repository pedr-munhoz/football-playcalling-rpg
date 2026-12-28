using System.Diagnostics;
using System.Text;
using System.Text.Json;
using Microsoft.Playwright;
using Playcalling.Specs.Support;
using Reqnroll;
using Xunit;

namespace Playcalling.Specs;

[Binding]
public sealed class ReportVersionSteps
{
    private readonly Stack<IAsyncDisposable> _started = new();
    private readonly Stopwatch _sinceOpening = new();

    private string _frontendVersion = "1.0.0";
    private string? _backendVersion;
    private Func<Task<Uri>>? _startOtherBackend;

    private LocalServer _backend = null!;
    private GrafanaReceiver _grafana = null!;
    private IPage _page = null!;
    private Task _opening = null!;
    private DateTimeOffset _openedAt;

    [Given("the frontend's version is {string}")]
    public void GivenTheFrontendsVersionIs(string version) => _frontendVersion = version;

    [Given("the backend's version is {string}")]
    public void GivenTheBackendsVersionIs(string version) => _backendVersion = version;

    [Given("the backend responds {string}")]
    public void GivenTheBackendResponds(string response) =>
        _startOtherBackend = () => StartStandInAsync(StandInBackend.StartWithErrorAsync(response, _backendVersion));

    [Given("the backend does not answer")]
    public void GivenTheBackendDoesNotAnswer() =>
        _startOtherBackend = () => StartStandInAsync(StandInBackend.StartWithoutAnswersAsync());

    [Given("the backend answers normally with an empty version")]
    public void GivenTheBackendAnswersWithAnEmptyVersion() =>
        _startOtherBackend = () => StartStandInAsync(StandInBackend.StartWithEmptyVersionAsync());

    [Given("the backend is switched off")]
    public void GivenTheBackendIsSwitchedOff() =>
        _startOtherBackend = () => Task.FromResult(LocalServer.FreeLocalUrl());

    [Given("the page is open and shows \"Version {word}\"")]
    public async Task GivenThePageIsOpenAndShowsVersion(string version)
    {
        _backendVersion = version;
        await WhenTheDeveloperOpensThePage();
        await ThenThePageShows($"Version {version}");
    }

    [When("the developer opens the page")]
    public async Task WhenTheDeveloperOpensThePage()
    {
        var backendUrl = await StartBackendAsync();
        _started.Push(_grafana = await GrafanaReceiver.StartAsync());
        var frontend = await LocalServer.StartFrontendAsync(backendUrl, _frontendVersion, _grafana);
        _started.Push(frontend);
        var chrome = await Chrome.StartAsync();
        _started.Push(chrome);
        _page = await chrome.NewPageAsync();

        _openedAt = DateTimeOffset.UtcNow;
        _sinceOpening.Start();
        // Not awaited: the page may take 10 seconds to arrive, and the next steps watch that time.
        _opening = _page.GotoAsync(frontend.Url.ToString());
    }

    [When("10 seconds pass")]
    public async Task When10SecondsPass()
    {
        await WaitUntilOpenForAsync(TimeSpan.FromSeconds(9));
        Assert.False(_opening.IsCompleted, "The page arrived before the backend had 10 seconds to answer.");
        await WaitUntilOpenForAsync(TimeSpan.FromSeconds(10));
        await _opening.WaitAsync(TimeSpan.FromSeconds(2), TestContext.Current.CancellationToken);
    }

    [When("version {string} is released")]
    public async Task WhenVersionIsReleased(string version)
    {
        await _backend.DisposeAsync();
        _started.Push(_backend = await LocalServer.StartBackendAsync(version, _backend.Url));
    }

    [When("the developer reloads the page")]
    public Task WhenTheDeveloperReloadsThePage() => _page.ReloadAsync();

    [When("the page stays open for 30 seconds")]
    public Task WhenThePageStaysOpenFor30Seconds() =>
        Task.Delay(TimeSpan.FromSeconds(30), TestContext.Current.CancellationToken);

    // The whole page is compared, so this also fails when anything else is on it.
    [Then("the page shows {string}")]
    [Then("the page shows only {string}")]
    public async Task ThenThePageShows(string text)
    {
        await _opening;
        await Assertions.Expect(_page.Locator("body")).ToHaveTextAsync(text, new() { UseInnerText = true });
    }

    [Then("the page still shows {string}")]
    public async Task ThenThePageStillShows(string text) =>
        Assert.Equal(text, (await _page.Locator("body").InnerTextAsync()).Trim());

    [Then("the page shows {string} within 1 second")]
    public async Task ThenThePageShowsWithin1Second(string text)
    {
        await ThenThePageShows(text);
        Assert.InRange(_sinceOpening.Elapsed, TimeSpan.Zero, TimeSpan.FromSeconds(1));
    }

    [Then("Grafana has a record of the failure with its time and")]
    public async Task ThenGrafanaHasARecordOfTheFailure(DataTable expected)
    {
        await _opening;
        var waited = Stopwatch.StartNew();
        while (_grafana.Requests.Count == 0 && waited.Elapsed < TimeSpan.FromSeconds(5))
        {
            await Task.Delay(50, TestContext.Current.CancellationToken);
        }

        var request = Assert.Single(_grafana.Requests);
        Assert.Equal("POST", request.Method);
        Assert.Equal(_grafana.LogsUrl.AbsolutePath, request.Path);
        Assert.Equal("application/json", request.ContentType);
        var credentials = Convert.ToBase64String(Encoding.UTF8.GetBytes($"{GrafanaReceiver.InstanceId}:{GrafanaReceiver.Token}"));
        Assert.Equal($"Basic {credentials}", request.Authorization);

        var resource = Assert.Single(request.Body.GetProperty("resourceLogs").EnumerateArray());
        var scope = Assert.Single(resource.GetProperty("scopeLogs").EnumerateArray());
        var record = Assert.Single(scope.GetProperty("logRecords").EnumerateArray());

        var nanoseconds = long.Parse(record.GetProperty("timeUnixNano").GetString()!);
        var time = DateTimeOffset.FromUnixTimeMilliseconds(nanoseconds / 1_000_000);
        // The record's time has whole milliseconds, so it can be up to one before the opening.
        Assert.InRange(time, _openedAt.AddMilliseconds(-1), DateTimeOffset.UtcNow);

        var row = Assert.Single(expected.Rows);
        Assert.Equal(row["frontend version"], Attribute(record, "frontend.version"));
        Assert.Equal(row["backend version"], Attribute(record, "backend.version"));
        Assert.Equal(row["error"], record.GetProperty("body").GetProperty("stringValue").GetString());
    }

    [AfterScenario]
    public async Task StopEverythingAsync()
    {
        try
        {
            if (_started.TryPop(out var last))
            {
                await last.DisposeAsync();
            }
        }
        finally
        {
            if (_started.Count > 0)
            {
                await StopEverythingAsync();
            }
        }
    }

    private static string? Attribute(JsonElement record, string key) =>
        Assert.Single(record.GetProperty("attributes").EnumerateArray(), a => a.GetProperty("key").GetString() == key)
            .GetProperty("value").GetProperty("stringValue").GetString();

    private async Task<Uri> StartBackendAsync()
    {
        if (_startOtherBackend is not null)
        {
            return await _startOtherBackend();
        }

        _started.Push(_backend = await LocalServer.StartBackendAsync(_backendVersion!));
        return _backend.Url;
    }

    private async Task<Uri> StartStandInAsync(Task<StandInBackend> starting)
    {
        var standIn = await starting;
        _started.Push(standIn);
        return standIn.Url;
    }

    private async Task WaitUntilOpenForAsync(TimeSpan time)
    {
        if (time > _sinceOpening.Elapsed)
        {
            await Task.Delay(time - _sinceOpening.Elapsed, TestContext.Current.CancellationToken);
        }
    }
}
