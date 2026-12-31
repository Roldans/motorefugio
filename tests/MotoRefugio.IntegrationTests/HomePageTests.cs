using System.Net;
using Microsoft.AspNetCore.Mvc.Testing;
using Xunit;

namespace MotoRefugio.IntegrationTests;

public class HomePageTests : IClassFixture<WebApplicationFactory<Program>>
{
    private readonly WebApplicationFactory<Program> _factory;

    public HomePageTests(WebApplicationFactory<Program> factory) => _factory = factory.WithWebHostBuilder(b => b.UseSetting("Jobs:Enabled", "false"));

    [Fact]
    public async Task GetHomePage_ReturnsOk()
    {
        using var client = _factory.CreateClient();
        using var response = await client.GetAsync("/", TestContext.Current.CancellationToken);
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
    }
}
