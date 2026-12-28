using Playcalling.Specs.Support;
using Xunit;

namespace Playcalling.Specs;

public class BrowserSupportTests(RunningApp app) : IClassFixture<RunningApp>
{
    [Fact]
    public async Task Chrome_opens_the_frontend_while_the_backend_runs()
    {
        var page = await app.Chrome.NewPageAsync();

        await page.GotoAsync(app.Frontend.Url.ToString());

        Assert.Equal(1, await page.Locator("main").CountAsync());
    }
}
