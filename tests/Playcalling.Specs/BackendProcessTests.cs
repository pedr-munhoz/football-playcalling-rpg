using System.Diagnostics;
using System.Net;
using System.Text.Json;
using Playcalling.Specs.Support;
using Xunit;

namespace Playcalling.Specs;

public class BackendProcessTests
{
    [Fact]
    public async Task A_request_in_progress_finishes_before_the_backend_stops()
    {
        await using var backend = await LocalServer.StartBackendWithTestPathsAsync("1.0.0");
        using var client = LocalClient.Create(backend.Url);
        using var response = await client.GetAsync(
            BackendTestPaths.FinishesAfterStop, HttpCompletionOption.ResponseHeadersRead, TestContext.Current.CancellationToken);

        backend.RequestStop();

        Assert.Equal("finished", await response.Content.ReadAsStringAsync(TestContext.Current.CancellationToken));
        Assert.Equal(0, await backend.WaitForExitCodeAsync());
    }

    [Fact]
    public async Task Every_line_of_output_is_JSON_with_the_version()
    {
        await using var backend = await LocalServer.StartBackendWithTestPathsAsync("1.10");
        using var client = LocalClient.Create(backend.Url);
        foreach (var path in new[] { "/health/live", "/health/ready", "/version" })
        {
            using var answer = await client.GetAsync(path, TestContext.Current.CancellationToken);
            Assert.Equal(HttpStatusCode.OK, answer.StatusCode);
        }

        using var failure = await client.GetAsync(BackendTestPaths.Failure, TestContext.Current.CancellationToken);
        Assert.Equal(HttpStatusCode.InternalServerError, failure.StatusCode);
        backend.RequestStop();
        Assert.Equal(0, await backend.WaitForExitCodeAsync());

        var lines = ParseWithVersion(backend.OutputLines, "1.10");
        Assert.Contains(lines, line => Text(line, "message").StartsWith("Now listening on"));
        Assert.Contains(lines, line => Text(line, "message").StartsWith("Application is shutting down"));
        var error = Assert.Single(lines, line => Text(line, "level") == "Error");
        Assert.Contains("Test failure\nwith a second line", Text(error, "exception"));
        // Requests are not logged: health checks would fill the log.
        Assert.All(lines, line => Assert.True(
            line.TryGetProperty("exception", out _) || Text(line, "category") == "Microsoft.Hosting.Lifetime", line.ToString()));
    }

    [Fact]
    public async Task An_exception_that_stops_the_backend_is_also_JSON_with_the_version()
    {
        await using var backend = await LocalServer.StartBackendAsync("1.0.0");

        // The address is taken, so the second backend can't start.
        var dll = Path.Combine(AppContext.BaseDirectory, "Playcalling.Api.dll");
        var startInfo = new ProcessStartInfo("dotnet", [dll, "--urls", backend.Url.ToString()])
        {
            RedirectStandardOutput = true,
            RedirectStandardError = true,
        };
        startInfo.Environment["Playcalling__Version"] = "1.0.1";
        using var second = Process.Start(startInfo)!;
        try
        {
            var output = second.StandardOutput.ReadToEndAsync(TestContext.Current.CancellationToken);
            var errors = second.StandardError.ReadToEndAsync(TestContext.Current.CancellationToken);
            await second.WaitForExitAsync(TestContext.Current.CancellationToken).WaitAsync(TimeSpan.FromSeconds(30), TestContext.Current.CancellationToken);

            Assert.Equal(1, second.ExitCode);
            Assert.Empty(await errors);
            var lines = ParseWithVersion((await output).Split('\n', StringSplitOptions.RemoveEmptyEntries), "1.0.1");
            Assert.Contains(lines, line => Text(line, "level") == "Critical");
        }
        finally
        {
            second.Kill(entireProcessTree: true);
        }
    }

    private static List<JsonElement> ParseWithVersion(IEnumerable<string> output, string version)
    {
        var lines = output.Select(line => JsonSerializer.Deserialize<JsonElement>(line)).ToList();
        Assert.NotEmpty(lines);
        Assert.All(lines, line => Assert.Equal(version, Text(line, "version")));
        return lines;
    }

    private static string Text(JsonElement line, string field) => line.GetProperty(field).GetString()!;
}
