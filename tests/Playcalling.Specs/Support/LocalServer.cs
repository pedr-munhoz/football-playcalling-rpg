using System.ComponentModel;
using System.Diagnostics;
using System.Net;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using Xunit;

namespace Playcalling.Specs.Support;

/// <summary>A server process on a free local port. Disposing it stops the process.</summary>
public sealed class LocalServer : IAsyncDisposable
{
    private const int SigTerm = 15;

    private static readonly TimeSpan StartTimeout = TimeSpan.FromSeconds(30);
    private static readonly TimeSpan StopTimeout = TimeSpan.FromSeconds(15);

    private readonly string _name;
    private readonly Process _process;
    private readonly List<string> _output = [];
    private bool _disposed;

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

    public bool HasExited => _process.HasExited;

    /// <summary>What the process has written so far. Complete once the process has stopped.</summary>
    public IReadOnlyList<string> OutputLines
    {
        get
        {
            lock (_output)
            {
                return [.. _output];
            }
        }
    }

    /// <summary>Starts the backend as the given version. A release starts the new version at the old one's address.</summary>
    public static Task<LocalServer> StartBackendAsync(string version, Uri? url = null) => StartBackendAsync(version, url, []);

    /// <summary>Starts the real backend with the paths of <see cref="BackendTestPaths"/> added.</summary>
    public static Task<LocalServer> StartBackendWithTestPathsAsync(string version)
    {
        var tests = Path.Combine(AppContext.BaseDirectory, typeof(BackendTestPaths).Assembly.GetName().Name!);
        // With the tests' own dependency list, the backend can load the tests' assembly.
        return StartBackendAsync(
            version, null, ["exec", "--depsfile", $"{tests}.deps.json", "--runtimeconfig", $"{tests}.runtimeconfig.json"]);
    }

    private static Task<LocalServer> StartBackendAsync(string version, Uri? url, string[] dotnetArguments)
    {
        // The project reference copies the backend next to the tests.
        var dll = Path.Combine(AppContext.BaseDirectory, "Playcalling.Api.dll");
        url ??= FreeLocalUrl();
        var startInfo = new ProcessStartInfo("dotnet", [.. dotnetArguments, dll, "--urls", url.ToString()]);
        startInfo.Environment["Playcalling__Version"] = version;
        if (dotnetArguments.Length > 0)
        {
            startInfo.Environment["ASPNETCORE_HOSTINGSTARTUPASSEMBLIES"] = typeof(BackendTestPaths).Assembly.GetName().Name;
        }

        return StartAsync("backend", url, url, startInfo);
    }

    public static Task<LocalServer> StartFrontendAsync(Uri backendUrl, string version, GrafanaReceiver grafana, string nodeOptions = "")
    {
        var script = Path.Combine(RepositoryRoot(), "web", ".output", "server", "index.mjs");
        if (!File.Exists(script))
        {
            throw new InvalidOperationException(
                $"The built frontend is missing: {script}. Run `npm ci` and `npm run build` in web/, then run the tests again.");
        }

        var url = FreeLocalUrl();
        var startInfo = new ProcessStartInfo("node", [script]);
        startInfo.Environment["NODE_OPTIONS"] = nodeOptions;
        startInfo.Environment["NITRO_HOST"] = url.Host;
        startInfo.Environment["NITRO_PORT"] = url.Port.ToString();
        startInfo.Environment["NUXT_BACKEND_URL"] = backendUrl.ToString();
        startInfo.Environment["NUXT_FRONTEND_VERSION"] = version;
        startInfo.Environment["NUXT_GRAFANA_LOGS_URL"] = grafana.LogsUrl.ToString();
        startInfo.Environment["NUXT_GRAFANA_INSTANCE_ID"] = GrafanaReceiver.InstanceId;
        startInfo.Environment["NUXT_GRAFANA_TOKEN"] = GrafanaReceiver.Token;

        // A static file: opening the page here would call the backend, and record a failure that no scenario caused.
        return StartAsync("frontend", url, new Uri(url, "/_nuxt/builds/latest.json"), startInfo);
    }

    /// <summary>Sends SIGTERM, as a hosting service does to stop an app.</summary>
    public void RequestStop() => Assert.Equal(0, Kill(_process.Id, SigTerm));

    /// <summary>Waits until the server takes no new connections. It does that first when it stops.</summary>
    public async Task WaitUntilItStopsListeningAsync()
    {
        var waited = Stopwatch.StartNew();
        while (waited.Elapsed < StopTimeout)
        {
            using var client = new TcpClient();
            try
            {
                await client.ConnectAsync(IPAddress.Loopback, Url.Port);
            }
            catch (SocketException)
            {
                return;
            }

            await Task.Delay(20);
        }

        throw new TimeoutException($"The {_name} still listened {StopTimeout.TotalSeconds} seconds after the stop.\n{Output()}");
    }

    /// <summary>Waits until the process has stopped by itself, and returns its exit code.</summary>
    public async Task<int> WaitForExitCodeAsync()
    {
        try
        {
            await _process.WaitForExitAsync().WaitAsync(StopTimeout);
        }
        catch (TimeoutException e)
        {
            throw new TimeoutException($"The {_name} didn't stop within {StopTimeout.TotalSeconds} seconds.\n{Output()}", e);
        }

        return _process.ExitCode;
    }

    [DllImport("libc", EntryPoint = "kill", SetLastError = true)]
    private static extern int Kill(int processId, int signal);

    public async ValueTask DisposeAsync()
    {
        // A release stops the old backend before the scenario ends.
        if (_disposed)
        {
            return;
        }

        _disposed = true;

        // Kill does nothing when the process has already stopped.
        _process.Kill(entireProcessTree: true);
        await _process.WaitForExitAsync();
        _process.Dispose();
    }

    private static async Task<LocalServer> StartAsync(string name, Uri url, Uri readyUrl, ProcessStartInfo startInfo)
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
            await server.WaitUntilItAnswersAsync(readyUrl);
            return server;
        }
        catch
        {
            await server.DisposeAsync();
            throw;
        }
    }

    private async Task WaitUntilItAnswersAsync(Uri readyUrl)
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
                using var response = await client.GetAsync(readyUrl);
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
        // The end of the output arrives as null.
        if (line is null)
        {
            return;
        }

        lock (_output)
        {
            _output.Add(line);
        }
    }

    private string Output() => string.Join('\n', OutputLines);

    /// <summary>A local address where nothing listens.</summary>
    public static Uri FreeLocalUrl()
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
