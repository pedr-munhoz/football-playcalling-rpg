using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Http.Features;

namespace Playcalling.Specs.Support;

/// <summary>Answers every request in one fixed way that the real backend can't be made to answer in.</summary>
public sealed class StandInBackend : IAsyncDisposable
{
    private readonly WebApplication _app;
    private readonly TaskCompletionSource _firstArrival = new(TaskCreationOptions.RunContinuationsAsynchronously);

    private StandInBackend(WebApplication app, Uri url)
    {
        _app = app;
        Url = url;
    }

    public Uri Url { get; }

    /// <summary>Completes when the first request is here, before its answer.</summary>
    public Task FirstArrival => _firstArrival.Task;

    /// <summary>Responds with a status such as "500: Internal Server Error", and the version header if there is a version.</summary>
    public static Task<StandInBackend> StartWithErrorAsync(string response, string? version)
    {
        var parts = response.Split(": ", 2);
        return StartAsync(async context =>
        {
            context.Response.StatusCode = int.Parse(parts[0]);
            context.Features.GetRequiredFeature<IHttpResponseFeature>().ReasonPhrase = parts[1];
            if (version is not null)
            {
                context.Response.Headers["X-Backend-Version"] = version;
            }

            await context.Response.WriteAsync("Internal details that the page must not show");
        });
    }

    public static Task<StandInBackend> StartWithEmptyVersionAsync() =>
        StartAsync(context =>
        {
            context.Response.ContentType = "text/plain";
            return Task.CompletedTask;
        });

    /// <summary>Answers with the version, but not before <paramref name="answerWhen"/> completes.</summary>
    public static Task<StandInBackend> StartWithVersionAsync(string version, Task answerWhen) =>
        StartAsync(async context =>
        {
            await answerWhen.WaitAsync(context.RequestAborted);
            await context.Response.WriteAsync(version);
        });

    /// <summary>Accepts requests and never answers them.</summary>
    public static Task<StandInBackend> StartWithoutAnswersAsync() =>
        StartAsync(context => Task.Delay(Timeout.Infinite, context.RequestAborted)
            .ContinueWith(_ => { }, TaskScheduler.Default));

    public async ValueTask DisposeAsync() => await _app.DisposeAsync();

    private static async Task<StandInBackend> StartAsync(RequestDelegate answer)
    {
        var builder = WebApplication.CreateEmptyBuilder(new());
        builder.WebHost.UseKestrelCore();
        var app = builder.Build();
        var url = LocalServer.FreeLocalUrl();
        app.Urls.Add(url.ToString());
        var backend = new StandInBackend(app, url);
        app.Run(context =>
        {
            backend._firstArrival.TrySetResult();
            return answer(context);
        });
        await app.StartAsync();
        return backend;
    }
}
