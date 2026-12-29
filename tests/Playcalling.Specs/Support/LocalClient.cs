namespace Playcalling.Specs.Support;

public static class LocalClient
{
    /// <summary>A client that never uses a proxy, and gives up before the test run seems stuck.</summary>
    public static HttpClient Create(Uri baseAddress) =>
        new(new SocketsHttpHandler { UseProxy = false, AllowAutoRedirect = false })
        {
            BaseAddress = baseAddress,
            Timeout = TimeSpan.FromSeconds(15),
        };
}
