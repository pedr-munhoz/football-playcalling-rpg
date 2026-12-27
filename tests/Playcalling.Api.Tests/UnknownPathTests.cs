using System.Net;
using Microsoft.AspNetCore.Mvc.Testing;
using Xunit;

namespace Playcalling.Api.Tests;

public class UnknownPathTests(WebApplicationFactory<Program> factory) : IClassFixture<WebApplicationFactory<Program>>
{
    [Fact]
    public async Task A_request_to_an_unknown_path_returns_404()
    {
        using var client = factory.CreateClient();

        using var response = await client.GetAsync("/unknown", TestContext.Current.CancellationToken);

        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }
}
