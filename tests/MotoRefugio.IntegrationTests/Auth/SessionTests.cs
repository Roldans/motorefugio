using System.Net;
using Microsoft.AspNetCore.Mvc.Testing;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data.Entities;
using Xunit;

namespace MotoRefugio.IntegrationTests.Auth;

public class SessionTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private FormClient Client()
    {
        TestEnvironment.RequireDatabase();
        return factory.CreateFormClient();
    }

    [Fact]
    public async Task SignIn_SetsAHardenedThirtyDayCookie()
    {
        using var client = Client();
        var account = await AuthTestSupport.AddAccountAsync(factory);

        using var response = await AuthTestSupport.SignInAsync(factory, client, account);

        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        var cookie = AuthTestSupport.SessionCookie(response);
        Assert.NotNull(cookie);
        Assert.True(cookie.HttpOnly);
        Assert.True(cookie.Secure);
        Assert.Equal(Microsoft.Net.Http.Headers.SameSiteMode.Lax, cookie.SameSite);
        Assert.Equal(TimeSpan.FromDays(30), cookie.MaxAge);
        Assert.NotNull(cookie.Expires);
        Assert.InRange(
            Math.Abs((cookie.Expires.Value - factory.Time.GetUtcNow().AddDays(30)).TotalSeconds), 0, 2);
        Assert.Equal("/", cookie.Path.Value);
    }

    [Fact]
    public async Task SignIn_StoresOneRowWhoseKeyIsInsideTheCookie()
    {
        using var client = Client();
        var account = await AuthTestSupport.AddAccountAsync(factory);

        using var response = await AuthTestSupport.SignInAsync(factory, client, account);

        var cookie = AuthTestSupport.SessionCookie(response)!;
        var rows = await AuthTestSupport.SessionsAsync(factory, account.Id);
        var row = Assert.Single(rows);
        Assert.Equal(AuthTestSupport.SessionKeyFromCookie(factory, cookie.Value.Value!), row.Key);
        Assert.NotEqual(row.Key, cookie.Value.Value);
        Assert.Equal(SignInKinds.Magic, row.SignInKind);
        Assert.Equal(factory.Time.GetUtcNow().AddDays(30), row.ExpiresAt);
    }

    [Fact]
    public async Task Ticket_HoldsExactlyTheThreeClaimsAndNoEmail()
    {
        using var client = Client();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        using var response = await AuthTestSupport.SignInAsync(factory, client, account, SignInKinds.EmailLink);

        var row = Assert.Single(await AuthTestSupport.SessionsAsync(factory, account.Id));
        var ticket = AuthTestSupport.ReadTicket(factory, row);

        var claims = ticket.Principal.Claims.OrderBy(c => c.Type, StringComparer.Ordinal).Select(c => (c.Type, c.Value)).ToArray();
        Assert.Equal(
            new[]
            {
                (AuthClaims.Id, account.Id.ToString(System.Globalization.CultureInfo.InvariantCulture)),
                (AuthClaims.PublicId, account.PublicId.ToString()),
                (AuthClaims.SignInKind, SignInKinds.EmailLink),
            }.OrderBy(c => c.Item1, StringComparer.Ordinal).ToArray(),
            claims);
        Assert.DoesNotContain(ticket.Principal.Claims, c => c.Value.Contains(account.Email, StringComparison.OrdinalIgnoreCase));
        Assert.DoesNotContain(ticket.Principal.Claims, c => c.Value.Contains(account.Pseudonym, StringComparison.OrdinalIgnoreCase));
    }

    [Fact]
    public async Task ModeratorClaim_IsAddedOnlyForAMagicLinkSignIn()
    {
        TestEnvironment.RequireDatabase();
        var moderator = await AuthTestSupport.AddAccountAsync(factory, b => b.AsModerator());
        var other = await AuthTestSupport.AddAccountAsync(factory, b => b.AsModerator());
        using var magicClient = Client();
        using var emailClient = Client();

        using var magic = await AuthTestSupport.SignInAsync(factory, magicClient, moderator, SignInKinds.Magic);
        using var emailLink = await AuthTestSupport.SignInAsync(factory, emailClient, other, SignInKinds.EmailLink);

        var magicTicket = AuthTestSupport.ReadTicket(factory, Assert.Single(await AuthTestSupport.SessionsAsync(factory, moderator.Id)));
        var emailTicket = AuthTestSupport.ReadTicket(factory, Assert.Single(await AuthTestSupport.SessionsAsync(factory, other.Id)));
        Assert.True(AuthClaims.IsModerator(magicTicket.Principal));
        Assert.False(AuthClaims.IsModerator(emailTicket.Principal));
    }

    [Fact]
    public async Task NonModerator_NeverGetsTheModeratorClaim()
    {
        using var client = Client();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        using var response = await AuthTestSupport.SignInAsync(factory, client, account, SignInKinds.Magic);

        var ticket = AuthTestSupport.ReadTicket(factory, Assert.Single(await AuthTestSupport.SessionsAsync(factory, account.Id)));

        Assert.False(AuthClaims.IsModerator(ticket.Principal));
    }

    [Fact]
    public async Task Session_IsAcceptedBeforeAndRejectedAfterThirtyDaysAndOneSecond()
    {
        using var client = Client();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        using var response = await AuthTestSupport.SignInAsync(factory, client, account);
        Assert.True(await AuthTestSupport.IsSignedInAsync(client));

        factory.Time.Advance(TimeSpan.FromDays(30) - TimeSpan.FromSeconds(1));
        Assert.True(await AuthTestSupport.IsSignedInAsync(client));

        factory.Time.Advance(TimeSpan.FromSeconds(2));
        Assert.False(await AuthTestSupport.IsSignedInAsync(client));
        Assert.Empty(await AuthTestSupport.SessionsAsync(factory, account.Id));
    }

    [Fact]
    public async Task SignOut_EndsOnlyThisSession()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        using var first = Client();
        using var second = Client();
        using var r1 = await AuthTestSupport.SignInAsync(factory, first, account);
        using var r2 = await AuthTestSupport.SignInAsync(factory, second, account);
        Assert.Equal(2, (await AuthTestSupport.SessionsAsync(factory, account.Id)).Count);

        using var signOut = await first.PostFormAsync("/es/signout/", [], null, Ct);

        Assert.Equal(HttpStatusCode.Redirect, signOut.StatusCode);
        Assert.Equal("/es/", signOut.Headers.Location?.OriginalString);
        Assert.False(await AuthTestSupport.IsSignedInAsync(first));
        Assert.True(await AuthTestSupport.IsSignedInAsync(second));
        Assert.Single(await AuthTestSupport.SessionsAsync(factory, account.Id));
    }

    [Fact]
    public async Task SignOutEverywhere_EndsEveryOtherSessionOfTheAccountAndNoOneElses()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        var bystander = await AuthTestSupport.AddAccountAsync(factory);
        using var first = Client();
        using var second = Client();
        using var third = Client();
        using var r1 = await AuthTestSupport.SignInAsync(factory, first, account);
        using var r2 = await AuthTestSupport.SignInAsync(factory, second, account);
        using var r3 = await AuthTestSupport.SignInAsync(factory, third, bystander);

        using var response = await first.PostFormAsync("/es/signout-everywhere/", [], null, Ct);

        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        Assert.Empty(await AuthTestSupport.SessionsAsync(factory, account.Id));
        Assert.False(await AuthTestSupport.IsSignedInAsync(first));
        Assert.False(await AuthTestSupport.IsSignedInAsync(second));
        Assert.True(await AuthTestSupport.IsSignedInAsync(third));
        Assert.Single(await AuthTestSupport.SessionsAsync(factory, bystander.Id));
    }

    [Fact]
    public async Task SignOutPages_AnswerGetWithAFormAndPostWithoutASessionGoesToSignIn()
    {
        using var client = Client();
        foreach (var url in new[] { "/es/signout/", "/es/signout-everywhere/" })
        {
            using var page = await client.GetAsync(url, Ct);
            Assert.Equal(HttpStatusCode.OK, page.StatusCode);
            using var post = await client.PostFormAsync(url, [], null, Ct);
            Assert.Equal(HttpStatusCode.Redirect, post.StatusCode);
            Assert.Equal("/es/signin/", post.Headers.Location?.OriginalString);
        }
    }

    [Fact]
    public async Task SecondSignInWithTheSameCookie_ReplacesTheSessionInsteadOfAddingOne()
    {
        TestEnvironment.RequireDatabase();
        var first = await AuthTestSupport.AddAccountAsync(factory);
        var second = await AuthTestSupport.AddAccountAsync(factory);
        using var client = Client();
        using var r1 = await AuthTestSupport.SignInAsync(factory, client, first);
        using var r2 = await AuthTestSupport.SignInAsync(factory, client, second);

        Assert.Empty(await AuthTestSupport.SessionsAsync(factory, first.Id));
        Assert.Single(await AuthTestSupport.SessionsAsync(factory, second.Id));
    }

    [Fact]
    public async Task SignInWithAnExistingCookie_NeverReusesTheOldSessionKey()
    {
        TestEnvironment.RequireDatabase();
        var accountA = await AuthTestSupport.AddAccountAsync(factory);
        var accountB = await AuthTestSupport.AddAccountAsync(factory);
        using var browser = Client();
        using var signInA = await AuthTestSupport.SignInAsync(factory, browser, accountA);
        var oldCookie = AuthTestSupport.SessionCookie(signInA)!.Value.Value!;
        var oldKey = AuthTestSupport.SessionKeyFromCookie(factory, oldCookie);

        using var signInB = await AuthTestSupport.SignInAsync(factory, browser, accountB);

        var newCookie = AuthTestSupport.SessionCookie(signInB)!.Value.Value!;
        var newKey = AuthTestSupport.SessionKeyFromCookie(factory, newCookie);
        Assert.NotEqual(oldKey, newKey);
        Assert.NotEqual(oldCookie, newCookie);
        Assert.Empty(await AuthTestSupport.SessionsAsync(factory, accountA.Id));
        var row = Assert.Single(await AuthTestSupport.SessionsAsync(factory, accountB.Id));
        Assert.Equal(newKey, row.Key);
        Assert.Single(await AuthTestSupport.SessionsAsync(factory));
        Assert.True(await AuthTestSupport.IsSignedInAsync(browser));

        using var http = factory.CreateClient(new WebApplicationFactoryClientOptions { AllowAutoRedirect = false });
        using var request = new HttpRequestMessage(HttpMethod.Get, "/es/");
        request.Headers.Add("Cookie", AuthRegistration.CookieName + "=" + oldCookie);
        using var response = await http.SendAsync(request, Ct);
        var html = await response.Content.ReadAsStringAsync(Ct);
        Assert.DoesNotContain("/es/signout/", html, StringComparison.Ordinal);
    }

    [Fact]
    public async Task FailedSignInLink_KeepsTheExistingSession()
    {
        using var client = Client();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        using var signIn = await AuthTestSupport.SignInAsync(factory, client, account);

        using var bad = await client.GetAsync("/s/" + new string('A', 43), Ct);

        Assert.True(await AuthTestSupport.IsSignedInAsync(client));
        Assert.Single(await AuthTestSupport.SessionsAsync(factory, account.Id));
    }

    [Fact]
    public async Task UnknownOrTamperedCookie_IsAnonymous()
    {
        TestEnvironment.RequireDatabase();
        using var http = factory.CreateClient(new WebApplicationFactoryClientOptions { AllowAutoRedirect = false });
        using var request = new HttpRequestMessage(HttpMethod.Get, "/es/");
        request.Headers.Add("Cookie", AuthRegistration.CookieName + "=" + Convert.ToBase64String(System.Security.Cryptography.RandomNumberGenerator.GetBytes(40)));

        using var response = await http.SendAsync(request, Ct);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var html = await response.Content.ReadAsStringAsync(Ct);
        Assert.DoesNotContain("/es/signout/", html, StringComparison.Ordinal);
    }
}
