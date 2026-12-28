using Xunit;

namespace Playcalling.Specs.Support;

/// <summary>The backend, the built frontend and Chrome, all running. Disposing it stops all three.</summary>
public sealed class RunningApp : IAsyncLifetime
{
    private readonly Stack<IAsyncDisposable> _started = new();

    public LocalServer Backend { get; private set; } = null!;

    public LocalServer Frontend { get; private set; } = null!;

    public Chrome Chrome { get; private set; } = null!;

    public async ValueTask InitializeAsync()
    {
        try
        {
            _started.Push(Backend = await LocalServer.StartBackendAsync());
            _started.Push(Frontend = await LocalServer.StartFrontendAsync());
            _started.Push(Chrome = await Chrome.StartAsync());
        }
        catch
        {
            await DisposeAsync();
            throw;
        }
    }

    public async ValueTask DisposeAsync()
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
                await DisposeAsync();
            }
        }
    }
}
