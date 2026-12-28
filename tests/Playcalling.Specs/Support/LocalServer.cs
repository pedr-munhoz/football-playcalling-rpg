using System.ComponentModel;
using System.Diagnostics;
using System.Net;
using System.Net.Sockets;
using System.Text;

namespace Playcalling.Specs.Support;

/// <summary>A server process on a free local port. Disposing it stops the process.</summary>
public sealed class LocalServer : IAsyncDisposable
{
    private static readonly TimeSpan StartTimeout = TimeSpan.FromSeconds(30);

    private readonly string _name;
    private readonly Process _process;
    private readonly StringBuilder _output = new();

    private LocalServer(string name, Uri url, ProcessStartInfo startInfo)
    {
        _name = name;
        Url = url;
        startInfo.RedirectStandardOutput = true;
        startInfo.RedirectStandardError = true;
        _process = new Process { StartInfo = startInfo };
        _process.OutputDataReceived += (_, e) => AddOutput(e.Data);
        _process.ErrorDataReceived += (_, e) => AddOutput(e.Data);
    }

    public Uri Url { get; }

    public static Task<LocalServer> StartBackendAsync()
    {
        // The project reference copies the backend next to the tests.
        var dll = Path.Combine(AppContext.BaseDirectory, "Playcalling.Api.dll");
        var url = FreeLocalUrl();
        var startInfo = new ProcessStartInfo("dotnet", [dll, "--urls", url.ToString()]);
        return StartAsync("backend", url, startInfo);
    }

    public static Task<LocalServer> StartFrontendAsync()
    {
        var script = Path.Combine(RepositoryRoot(), "web", ".output", "server", "index.mjs");
        if (!File.Exists(script))
        {
            throw new InvalidOperationException(
                $"The built frontend is missing: {script}. Run `npm ci` and `npm run build` in web/, then run the tests again.");
        }

        var url = FreeLocalUrl();
        var startInfo = new ProcessStartInfo("node", [script]);
        startInfo.Environment["NITRO_HOST"] = url.Host;
        startInfo.Environment["NITRO_PORT"] = url.Port.ToString();
        return StartAsync("frontend", url, startInfo);
    }

    public async ValueTask DisposeAsync()
    {
        // Kill does nothing when the process has already stopped.
        _process.Kill(entireProcessTree: true);
        await _process.WaitForExitAsync();
        _process.Dispose();
    }

    private static async Task<LocalServer> StartAsync(string name, Uri url, ProcessStartInfo startInfo)
    {
        var server = new LocalServer(name, url, startInfo);
        try
        {
            server._process.Start();
        }
        catch (Win32Exception e)
        {
            server._process.Dispose();
            throw new InvalidOperationException(
                $"The {name} didn't start. Install `{startInfo.FileName}` and make sure it is on the PATH.", e);
        }

        try
        {
            server._process.BeginOutputReadLine();
            server._process.BeginErrorReadLine();
            await server.WaitUntilItAnswersAsync();
            return server;
        }
        catch
        {
            await server.DisposeAsync();
            throw;
        }
    }

    private async Task WaitUntilItAnswersAsync()
    {
        using var client = new HttpClient(new SocketsHttpHandler { UseProxy = false, AllowAutoRedirect = false })
        {
            Timeout = TimeSpan.FromSeconds(5),
        };
        var waited = Stopwatch.StartNew();
        while (waited.Elapsed < StartTimeout)
        {
            if (_process.HasExited)
            {
                await _process.WaitForExitAsync();
                throw new InvalidOperationException(
                    $"The {_name} stopped with exit code {_process.ExitCode} before it answered.\n{Output()}");
            }

            try
            {
                // Any status is an answer: the backend has no page at "/".
                using var response = await client.GetAsync(Url);
                return;
            }
            catch (Exception e) when (e is HttpRequestException or TaskCanceledException)
            {
                await Task.Delay(100);
            }
        }

        throw new TimeoutException($"The {_name} didn't answer at {Url} within {StartTimeout.TotalSeconds} seconds.\n{Output()}");
    }

    private void AddOutput(string? line)
    {
        lock (_output)
        {
            _output.AppendLine(line);
        }
    }

    private string Output()
    {
        lock (_output)
        {
            return _output.ToString();
        }
    }

    private static Uri FreeLocalUrl()
    {
        using var listener = new TcpListener(IPAddress.Loopback, 0);
        listener.Start();
        return new Uri($"http://127.0.0.1:{((IPEndPoint)listener.LocalEndpoint).Port}");
    }

    private static string RepositoryRoot()
    {
        for (var folder = new DirectoryInfo(AppContext.BaseDirectory); folder is not null; folder = folder.Parent)
        {
            if (File.Exists(Path.Combine(folder.FullName, "Playcalling.slnx")))
            {
                return folder.FullName;
            }
        }

        throw new InvalidOperationException($"Playcalling.slnx is not in any folder above {AppContext.BaseDirectory}.");
    }
}
