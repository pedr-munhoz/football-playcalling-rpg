using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Playcalling.Specs.Support;

[assembly: HostingStartup(typeof(BackendTestPaths))]

namespace Playcalling.Specs.Support;

/// <summary>Adds paths to the real backend process, for what its own paths can't be made to do.</summary>
public sealed class BackendTestPaths : IHostingStartup, IStartupFilter
{
    public const string Failure = "/test/failure";
    public const string FinishesAfterStop = "/test/finishes-after-stop";

    public void Configure(IWebHostBuilder builder) =>
        builder.ConfigureServices(services => services.AddSingleton<IStartupFilter>(this));

    // The backend passes on the paths it doesn't know, so these run inside its own pipeline.
    public Action<IApplicationBuilder> Configure(Action<IApplicationBuilder> next) => app =>
    {
        next(app);
        app.Map(Failure, path => path.Run(_ => throw new InvalidOperationException("Test failure\nwith a second line")));
        app.Map(FinishesAfterStop, path => path.Run(FinishAfterStopAsync));
    };

    private static async Task FinishAfterStopAsync(HttpContext context)
    {
        // Sends the headers, so that the test knows that the request is in progress.
        await context.Response.Body.FlushAsync();

        var stopping = context.RequestServices.GetRequiredService<IHostApplicationLifetime>().ApplicationStopping;
        await Task.Delay(Timeout.Infinite, stopping).ContinueWith(_ => { }, TaskScheduler.Default);
        // Long enough for a backend that doesn't wait to be gone.
        await Task.Delay(500);
        await context.Response.WriteAsync("finished");
    }
}
