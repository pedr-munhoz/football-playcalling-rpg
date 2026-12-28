using System.Net;
using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.AspNetCore.TestHost;
using Microsoft.Extensions.DependencyInjection;
using Xunit;

namespace Playcalling.Api.Tests;

public class VersionTests(WebApplicationFactory<Program> factory) : IClassFixture<WebApplicationFactory<Program>>
{
    [Fact]
    public async Task The_version_comes_from_configuration()
    {
        using var client = CreateClient();

        using var response = await client.GetAsync("/version", TestContext.Current.CancellationToken);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal("1.2.3", await response.Content.ReadAsStringAsync(TestContext.Current.CancellationToken));
    }

    [Theory]
    [InlineData("/version", HttpStatusCode.OK)]
    [InlineData("/unknown", HttpStatusCode.NotFound)]
    [InlineData("/failure", HttpStatusCode.InternalServerError)]
    public async Task Every_response_carries_the_version(string path, HttpStatusCode status)
    {
        using var client = CreateClient();

        using var response = await client.GetAsync(path, TestContext.Current.CancellationToken);

        Assert.Equal(status, response.StatusCode);
        Assert.Equal("1.2.3", Assert.Single(response.Headers.GetValues("X-Backend-Version")));
    }

    private HttpClient CreateClient() =>
        factory.WithWebHostBuilder(host =>
        {
            // In Development, the developer exception page would hide a missing exception handler.
            host.UseEnvironment("Production");
            host.UseSetting("Playcalling:Version", "1.2.3");
            host.ConfigureTestServices(services => services.AddSingleton<IStartupFilter, FailingPath>());
        }).CreateClient();

    // The backend passes on the paths it doesn't know, so this throws inside the backend's own pipeline.
    private sealed class FailingPath : IStartupFilter
    {
        public Action<IApplicationBuilder> Configure(Action<IApplicationBuilder> next) => app =>
        {
            next(app);
            app.Map("/failure", failure => failure.Run(_ => throw new InvalidOperationException("Test failure")));
        };
    }
}
