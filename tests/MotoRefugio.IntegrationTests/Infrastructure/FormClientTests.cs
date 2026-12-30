using System.Net;
using Xunit;

namespace MotoRefugio.IntegrationTests.Infrastructure;

public class FormClientTests(TestFormFactory factory) : IClassFixture<TestFormFactory>
{
    private const string Page = TestFormStartupFilter.Path;

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private static KeyValuePair<string, string>[] Note(string value) => [new("note", value)];

    [Fact]
    public async Task PostFormAsync_SendsTheTokenReadFromThePage()
    {
        TestEnvironment.RequireDatabase();
        using var client = factory.CreateFormClient();
        using var response = await client.PostFormAsync(Page, Note("hello"), null, Ct);
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal("echo:hello", await response.Content.ReadAsStringAsync(Ct));
    }

    [Fact]
    public async Task PostWithoutToken_IsRejected()
    {
        TestEnvironment.RequireDatabase();
        using var client = factory.CreateFormClient();
        using var page = await client.GetAsync(Page, Ct);
        using var response = await client.PostFormWithoutTokenAsync(Page, Note("hello"), Ct);
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }

    [Fact]
    public async Task TokenFromAnotherSession_IsRejected()
    {
        TestEnvironment.RequireDatabase();
        using var first = factory.CreateFormClient();
        using var second = factory.CreateFormClient();
        var foreignToken = await first.GetTokenAsync(Page, Ct);
        using var page = await second.GetAsync(Page, Ct);
        using var response = await second.PostFormWithoutTokenAsync(
            Page, [.. Note("hello"), new(FormClient.TokenField, foreignToken)], Ct);
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }

    [Theory]
    [InlineData("<input type=\"hidden\" name=\"__RequestVerificationToken\" value=\"a&amp;b\">", "a&b")]
    [InlineData("<input value='x1' name='__RequestVerificationToken' />", "x1")]
    [InlineData("<input name=\"other\" value=\"nope\">", null)]
    public void ExtractToken_HandlesAttributeOrderAndEntities(string html, string? expected)
        => Assert.Equal(expected, FormClient.ExtractToken(html));
}
