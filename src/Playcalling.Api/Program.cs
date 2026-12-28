var builder = WebApplication.CreateBuilder(args);
builder.Services.AddProblemDetails();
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

app.Run();
