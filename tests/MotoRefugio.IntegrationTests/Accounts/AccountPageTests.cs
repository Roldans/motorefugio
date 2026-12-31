using System.Net;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Data.Entities;
using Xunit;

namespace MotoRefugio.IntegrationTests.Accounts;

public class AccountPageTests(LenientSignInFactory factory) : IClassFixture<LenientSignInFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private FormClient Client()
    {
        TestEnvironment.RequireDatabase();
        return factory.CreateFormClient();
    }

    [Theory]
    [InlineData("en", "account/")]
    [InlineData("es", "account/")]
    [InlineData("it", "account/")]
    [InlineData("es", "account/edit/")]
    [InlineData("es", "account/become-traveller/")]
    public async Task WithoutSession_RedirectsToSignIn(string language, string path)
    {
        using var client = Client();
        using var response = await client.GetAsync($"/{language}/{path}", Ct);

        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        Assert.StartsWith($"/{language}/signin/", response.Headers.Location?.OriginalString, StringComparison.Ordinal);
    }

    [Fact]
    public async Task WithSession_ShowsOwnDataOnly()
    {
        using var client = Client();
        var me = await AuthTestSupport.AddAccountAsync(factory, b => b.WithLanguages("es", "it").WithInterfaceLanguage("es"));
        var other = await AuthTestSupport.AddAccountAsync(factory);
        using var signIn = await AuthTestSupport.SignInAsync(factory, client, me);
        Assert.Equal(HttpStatusCode.Redirect, signIn.StatusCode);

        using var response = await client.GetAsync("/es/account/", Ct);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Contains("no-store", response.Headers.CacheControl?.ToString(), StringComparison.Ordinal);
        var html = await response.Content.ReadAsStringAsync(Ct);
        Assert.Contains(me.Pseudonym, html, StringComparison.Ordinal);
        Assert.Contains(me.Email, html, StringComparison.Ordinal);
        Assert.Contains("Italiano", html, StringComparison.Ordinal);
        Assert.Contains("Espa", html, StringComparison.Ordinal);
        Assert.DoesNotContain(other.Pseudonym, html, StringComparison.Ordinal);
        Assert.DoesNotContain(other.Email, html, StringComparison.Ordinal);
        Assert.Contains("/es/account/edit/", html, StringComparison.Ordinal);
    }

    [Fact]
    public async Task Edit_ChangesAndPersistsTheProfile()
    {
        using var client = Client();
        var me = await AuthTestSupport.AddAccountAsync(factory);
        using var signIn = await AuthTestSupport.SignInAsync(factory, client, me);
        var pseudonym = Synthetic.Pseudonym();

        using var get = await client.GetAsync("/es/account/edit/", Ct);
        Assert.Equal(HttpStatusCode.OK, get.StatusCode);
        Assert.Contains(me.Pseudonym, await get.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);

        using var post = await client.PostFormAsync(
            "/es/account/edit/",
            [new("Pseudonym", pseudonym), new("Languages", "it"), new("Languages", "fr"), new("InterfaceLanguage", "en"), new("Email", "x@example.invalid")],
            null,
            Ct);

        Assert.Equal(HttpStatusCode.Redirect, post.StatusCode);
        Assert.Equal("/en/account/", post.Headers.Location?.OriginalString);
        var saved = await AuthTestSupport.ReloadAsync(factory, me.Id);
        Assert.Equal(pseudonym, saved.Pseudonym);
        Assert.Equal(["it", "fr"], saved.Languages);
        Assert.Equal("en", saved.InterfaceLanguage);
        Assert.Equal(me.Email, saved.Email);
    }

    [Fact]
    public async Task Edit_PseudonymTakenByAnotherAccount_IsRefused_AndOwnPseudonymIsAccepted()
    {
        using var client = Client();
        var other = await AuthTestSupport.AddAccountAsync(factory);
        var me = await AuthTestSupport.AddAccountAsync(factory);
        using var signIn = await AuthTestSupport.SignInAsync(factory, client, me);

        using var taken = await client.PostFormAsync(
            "/es/account/edit/",
            [new("Pseudonym", other.Pseudonym.ToUpperInvariant()), new("Languages", "es"), new("InterfaceLanguage", "es")],
            null,
            Ct);
        Assert.Equal(HttpStatusCode.OK, taken.StatusCode);
        Assert.Equal(me.Pseudonym, (await AuthTestSupport.ReloadAsync(factory, me.Id)).Pseudonym);

        using var own = await client.PostFormAsync(
            "/es/account/edit/",
            [new("Pseudonym", me.Pseudonym.ToUpperInvariant()), new("Languages", "es"), new("InterfaceLanguage", "es")],
            null,
            Ct);
        Assert.Equal(HttpStatusCode.Redirect, own.StatusCode);
        Assert.Equal(me.Pseudonym.ToUpperInvariant(), (await AuthTestSupport.ReloadAsync(factory, me.Id)).Pseudonym);
    }

    [Fact]
    public async Task Edit_WithoutAntiforgeryToken_IsRejected()
    {
        using var client = Client();
        var me = await AuthTestSupport.AddAccountAsync(factory);
        using var signIn = await AuthTestSupport.SignInAsync(factory, client, me);

        using var post = await client.PostFormWithoutTokenAsync(
            "/es/account/edit/",
            [new("Pseudonym", Synthetic.Pseudonym()), new("Languages", "es"), new("InterfaceLanguage", "es")],
            Ct);

        Assert.Equal(HttpStatusCode.BadRequest, post.StatusCode);
        Assert.Equal(me.Pseudonym, (await AuthTestSupport.ReloadAsync(factory, me.Id)).Pseudonym);
    }
}
