using Microsoft.Extensions.Logging.Console;

var builder = WebApplication.CreateBuilder(args);
builder.Logging.ClearProviders();
builder.Logging.AddConsole(console => console.FormatterName = JsonLogFormatter.FormatterName);
builder.Logging.AddConsoleFormatter<JsonLogFormatter, ConsoleFormatterOptions>();
// Otherwise every request is logged, health checks included. The start and stop messages have another category.
builder.Logging.AddFilter("Microsoft.AspNetCore", LogLevel.Warning);
builder.Services.AddProblemDetails();
builder.Services.AddHealthChecks();
var app = builder.Build();

var version = app.Configuration["Playcalling:Version"] ?? "";

// On starting, because the exception handler clears the headers that are set before it runs.
app.Use((context, next) =>
{
    context.Response.OnStarting(() =>
    {
        context.Response.Headers["X-Backend-Version"] = version;
        return Task.CompletedTask;
    });
    return next(context);
});
// Without a handler, the server itself answers an exception, and leaves the header out.
app.UseExceptionHandler();

app.MapGet("/version", () => version);
// Liveness runs no checks: a restart doesn't repair what a readiness check finds, such as a missing database.
app.MapHealthChecks("/health/live", new() { Predicate = _ => false });
app.MapHealthChecks("/health/ready");

// Not app.Run(): an exception that leaves it is written by .NET itself, as plain text without the version.
try
{
    await app.StartAsync();
    await app.WaitForShutdownAsync();
    return 0;
}
catch (Exception e)
{
    app.Logger.LogCritical(e, "The backend stopped because of an unhandled exception");
    return 1;
}
finally
{
    // Also writes the log lines that are still waiting.
    await app.DisposeAsync();
}
