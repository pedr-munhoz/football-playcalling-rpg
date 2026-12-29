using System.Collections.Concurrent;
using System.Text.Json;
using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Http;

namespace Playcalling.Specs.Support;

/// <summary>A local stand-in for Grafana that keeps what the app sent.</summary>
public sealed class GrafanaReceiver : IAsyncDisposable
{
    // Made up: only this receiver sees them.
    public const string InstanceId = "12345";
    public const string Token = "test-token";

    private readonly WebApplication _app;
    private readonly int _status;
    private readonly Task _answerWhen;
    private readonly TaskCompletionSource _firstArrival = new(TaskCreationOptions.RunContinuationsAsynchronously);
    private readonly ConcurrentQueue<ReceivedRequest> _requests = new();

    private GrafanaReceiver(WebApplication app, Uri url, int status, Task answerWhen)
    {
        _app = app;
        _status = status;
        _answerWhen = answerWhen;
        LogsUrl = new Uri(url, "/otlp/v1/logs");
    }

    public Uri LogsUrl { get; }

    /// <summary>The requests that got an answer. One whose sender left before that is not in it.</summary>
    public IReadOnlyList<ReceivedRequest> Requests => [.. _requests];

    /// <summary>Completes when the first request is here, before its answer.</summary>
    public Task FirstArrival => _firstArrival.Task;

    /// <summary>Answers with the status, but not before <paramref name="answerWhen"/> completes.</summary>
    public static async Task<GrafanaReceiver> StartAsync(int status = 200, Task? answerWhen = null)
    {
        var builder = WebApplication.CreateEmptyBuilder(new());
        builder.WebHost.UseKestrelCore();
        var app = builder.Build();
        var url = LocalServer.FreeLocalUrl();
        app.Urls.Add(url.ToString());
        var receiver = new GrafanaReceiver(app, url, status, answerWhen ?? Task.CompletedTask);
        app.Run(receiver.KeepAsync);
        await app.StartAsync();
        return receiver;
    }

    public async ValueTask DisposeAsync() => await _app.DisposeAsync();

    private async Task KeepAsync(HttpContext context)
    {
        using var body = await JsonDocument.ParseAsync(context.Request.Body);
        _firstArrival.TrySetResult();
        await _answerWhen.WaitAsync(context.RequestAborted);
        _requests.Enqueue(new ReceivedRequest(
            context.Request.Method,
            context.Request.Path,
            context.Request.ContentType,
            context.Request.Headers.Authorization.ToString(),
            body.RootElement.Clone()));
        context.Response.StatusCode = _status;
        context.Response.ContentType = "application/json";
        await context.Response.WriteAsync("{}");
    }

    public sealed record ReceivedRequest(string Method, string Path, string? ContentType, string Authorization, JsonElement Body);
}
