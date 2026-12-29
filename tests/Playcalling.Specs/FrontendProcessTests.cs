using System.Net;
using System.Text.Json;
using Playcalling.Specs.Support;
using Xunit;

namespace Playcalling.Specs;

public class FrontendProcessTests
{
    // Long enough for a frontend that doesn't wait to be gone: that took about 25 ms.
    private static readonly TimeSpan TimeToExitTooEarly = TimeSpan.FromMilliseconds(750);

    [Fact]
    public async Task Without_the_backend_the_health_addresses_answer_200_and_record_nothing()
    {
        await using var grafana = await GrafanaReceiver.StartAsync();
        await using var frontend = await LocalServer.StartFrontendAsync(LocalServer.FreeLocalUrl(), "1.0.0", grafana);

        await AssertHealthyAsync(frontend);

        // A stopping frontend sends its records first, so none can arrive after this.
        frontend.RequestStop();
        Assert.Equal(0, await frontend.WaitForExitCodeAsync());
        Assert.Empty(grafana.Requests);
        Assert.DoesNotContain(frontend.OutputLines, line => line.Contains("Failure record"));
    }

    [Fact]
    public async Task The_health_addresses_do_not_call_the_backend()
    {
        await using var grafana = await GrafanaReceiver.StartAsync();
        await using var backend = await StandInBackend.StartWithVersionAsync("1.0.0", Task.CompletedTask);
        await using var frontend = await LocalServer.StartFrontendAsync(backend.Url, "1.0.0", grafana);

        await AssertHealthyAsync(frontend);

        frontend.RequestStop();
        Assert.Equal(0, await frontend.WaitForExitCodeAsync());
        Assert.False(backend.FirstArrival.IsCompleted, "A health address called the backend.");
    }

    [Fact]
    public async Task A_page_in_progress_finishes_before_the_frontend_stops()
    {
        var answer = new TaskCompletionSource();
        await using var grafana = await GrafanaReceiver.StartAsync();
        await using var backend = await StandInBackend.StartWithVersionAsync("1.0.0", answer.Task);
        await using var frontend = await LocalServer.StartFrontendAsync(backend.Url, "1.0.0", grafana);
        using var client = LocalClient.Create(frontend.Url);
        var page = client.GetStringAsync("/", TestContext.Current.CancellationToken);
        await backend.FirstArrival.WaitAsync(TimeSpan.FromSeconds(5), TestContext.Current.CancellationToken);

        frontend.RequestStop();
        await frontend.WaitUntilItStopsListeningAsync();
        answer.SetResult();

        Assert.Contains("Version 1.0.0", await page);
        Assert.Equal(0, await frontend.WaitForExitCodeAsync());
    }

    [Theory]
    [InlineData(200)]
    [InlineData(503)]
    public async Task A_failure_record_being_sent_is_not_lost_when_the_frontend_stops(int grafanaStatus)
    {
        var answer = new TaskCompletionSource();
        await using var grafana = await GrafanaReceiver.StartAsync(grafanaStatus, answer.Task);
        await using var frontend = await LocalServer.StartFrontendAsync(LocalServer.FreeLocalUrl(), "1.10", grafana);
        using (var client = LocalClient.Create(frontend.Url))
        {
            Assert.Contains("System unavailable", await client.GetStringAsync("/", TestContext.Current.CancellationToken));
        }

        await grafana.FirstArrival.WaitAsync(TimeSpan.FromSeconds(5), TestContext.Current.CancellationToken);

        frontend.RequestStop();
        await frontend.WaitUntilItStopsListeningAsync();
        await Task.Delay(TimeToExitTooEarly, TestContext.Current.CancellationToken);
        Assert.False(frontend.HasExited, "The frontend stopped before Grafana answered.");
        answer.SetResult();

        Assert.Equal(0, await frontend.WaitForExitCodeAsync());
        var sent = Assert.Single(grafana.Requests).Body.GetProperty("resourceLogs")[0];
        Assert.Equal("1.10", Attribute(sent.GetProperty("resource"), "service.version"));
        Assert.Equal("1.10", Attribute(sent.GetProperty("scopeLogs")[0].GetProperty("logRecords")[0], "frontend.version"));

        var notSent = OwnLines(frontend, "1.10").Where(line => line.TryGetProperty("failure", out _)).ToList();
        if (grafanaStatus == 200)
        {
            Assert.Empty(notSent);
        }
        else
        {
            var line = Assert.Single(notSent);
            Assert.Equal("Failure record not sent (status 503)", line.GetProperty("message").GetString());
            Assert.Equal("unreachable", line.GetProperty("failure").GetProperty("error").GetString());
        }
    }

    [Fact]
    public async Task The_start_and_an_unhandled_error_are_each_logged_as_one_line_of_JSON_with_the_version()
    {
        // Fails in the server process soon after the start, outside any request.
        const string failLater = "--import=data:text/javascript,setTimeout(()=>{throw(new(Error)('Test-failure'))},1500)";
        await using var grafana = await GrafanaReceiver.StartAsync();
        await using var frontend = await LocalServer.StartFrontendAsync(
            LocalServer.FreeLocalUrl(), "1.10", grafana, failLater);

        for (var i = 0; i < 100 && !frontend.OutputLines.Any(line => line.StartsWith('{') && line.Contains("Test-failure")); i++)
        {
            await Task.Delay(100, TestContext.Current.CancellationToken);
        }

        frontend.RequestStop();
        Assert.Equal(0, await frontend.WaitForExitCodeAsync());

        Assert.Collection(
            OwnLines(frontend, "1.10"),
            start => Assert.Equal("Frontend starting", start.GetProperty("message").GetString()),
            error =>
            {
                Assert.Equal("error", error.GetProperty("level").GetString());
                Assert.Contains("Test-failure", error.GetProperty("error").GetString());
            });
    }

    private static async Task AssertHealthyAsync(LocalServer frontend)
    {
        using var client = LocalClient.Create(frontend.Url);
        foreach (var path in new[] { "/health/live", "/health/ready" })
        {
            using var response = await client.GetAsync(path, TestContext.Current.CancellationToken);
            Assert.Equal(HttpStatusCode.OK, response.StatusCode);
            Assert.Equal("Healthy", await response.Content.ReadAsStringAsync(TestContext.Current.CancellationToken));
        }
    }

    // Nitro writes "Listening on" and its own report of an unhandled error as plain text.
    private static List<JsonElement> OwnLines(LocalServer frontend, string version)
    {
        var lines = frontend.OutputLines.Where(line => line.StartsWith("{\""))
            .Select(line => JsonSerializer.Deserialize<JsonElement>(line)).ToList();
        Assert.All(lines, line => Assert.Equal(version, line.GetProperty("version").GetString()));
        return lines;
    }

    private static string? Attribute(JsonElement owner, string key) =>
        Assert.Single(owner.GetProperty("attributes").EnumerateArray(), a => a.GetProperty("key").GetString() == key)
            .GetProperty("value").GetProperty("stringValue").GetString();
}
