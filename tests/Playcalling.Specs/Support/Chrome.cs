using Microsoft.Playwright;
using Xunit;

namespace Playcalling.Specs.Support;

/// <summary>The installed Google Chrome, without a window. It can open only 127.0.0.1.</summary>
public sealed class Chrome : IAsyncDisposable
{
    private const string NoSandboxVariable = "PLAYCALLING_CHROME_NO_SANDBOX";

    private readonly IPlaywright _playwright;
    private readonly IBrowser _browser;

    private Chrome(IPlaywright playwright, IBrowser browser)
    {
        _playwright = playwright;
        _browser = browser;
    }

    // Nothing else turns Chrome's own sandbox off, not even a failed start.
    private static bool SandboxIsOff => Environment.GetEnvironmentVariable(NoSandboxVariable) == "1";

    public static async Task<Chrome> StartAsync()
    {
        var playwright = await Playwright.CreateAsync();
        try
        {
            var browser = await playwright.Chromium.LaunchAsync(new()
            {
                Channel = "chrome",
                Headless = true,
                // Playwright turns Chrome's sandbox off unless this is true.
                ChromiumSandbox = !SandboxIsOff,
                // Only local addresses: every other host fails to resolve, and no proxy can resolve it instead.
                Args = ["--no-proxy-server", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
            });
            return new Chrome(playwright, browser);
        }
        catch (PlaywrightException e) when (e.Message.Contains("is not found at"))
        {
            playwright.Dispose();
            throw new InvalidOperationException("Google Chrome is missing. Install it, then run the tests again.", e);
        }
        catch
        {
            playwright.Dispose();
            throw;
        }
    }

    public Task<IPage> NewPageAsync()
    {
        if (SandboxIsOff)
        {
            TestContext.Current.AddWarning($"Chrome's own sandbox is off, because {NoSandboxVariable} is 1.");
        }

        return _browser.NewPageAsync();
    }

    public async ValueTask DisposeAsync()
    {
        try
        {
            await _browser.DisposeAsync();
        }
        finally
        {
            _playwright.Dispose();
        }
    }
}
