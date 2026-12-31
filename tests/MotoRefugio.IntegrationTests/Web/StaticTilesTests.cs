using System.Net;
using System.Net.Http.Headers;
using Microsoft.AspNetCore.Mvc.Testing;
using MotoRefugio.IntegrationTests.Infrastructure;
using Xunit;

namespace MotoRefugio.IntegrationTests;

public class StaticTilesTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private const string Tiles = "/static/tiles/placeholder.pmtiles";

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private HttpClient Client()
    {
        TestEnvironment.RequireDatabase();
        return factory.CreateClient(new WebApplicationFactoryClientOptions { AllowAutoRedirect = false, BaseAddress = new Uri("https://localhost") });
    }

    [Fact]
    public async Task Pmtiles_RangeRequest_Returns206_WithTheRequestedBytes()
    {
        using var client = Client();
        using var full = await client.GetAsync(Tiles, Ct);
        var length = (await full.Content.ReadAsByteArrayAsync(Ct)).Length;
        using var request = new HttpRequestMessage(HttpMethod.Get, Tiles);
        request.Headers.Range = new RangeHeaderValue(0, 15);

        using var response = await client.SendAsync(request, Ct);

        Assert.Equal(HttpStatusCode.PartialContent, response.StatusCode);
        Assert.Equal($"bytes 0-15/{length}", response.Content.Headers.ContentRange?.ToString());
        Assert.Equal("application/octet-stream", response.Content.Headers.ContentType?.MediaType);
        var body = await response.Content.ReadAsByteArrayAsync(Ct);
        Assert.Equal(16, body.Length);
        Assert.StartsWith("PMTiles", System.Text.Encoding.ASCII.GetString(body), StringComparison.Ordinal);
    }

    [Fact]
    public async Task Pmtiles_FullRequest_Returns200_AndAdvertisesRanges()
    {
        using var client = Client();

        using var response = await client.GetAsync(Tiles, Ct);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Contains("bytes", response.Headers.AcceptRanges);
    }

    [Fact]
    public async Task Glyphs_AreServed_AsProtobuf()
    {
        using var client = Client();

        using var response = await client.GetAsync("/static/vendor/glyphs/NotoSans-Regular/0-255.pbf", Ct);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal("application/x-protobuf", response.Content.Headers.ContentType?.MediaType);
    }
}
