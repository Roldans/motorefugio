using System.Net;
using Microsoft.AspNetCore.DataProtection;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Domain;
using MotoRefugio.Web.Mail;
using Xunit;

namespace MotoRefugio.IntegrationTests.Constitution;

// The unsubscribe link works without signing in and a notification stops at once (FR-055 exception, C10).
[Trait("Category", "Constitution")]
public class UnsubscribeTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private FormClient Client()
    {
        TestEnvironment.RequireDatabase();
        return factory.CreateFormClient();
    }

    private string Token(Account account)
        => factory.Services.GetRequiredService<UnsubscribeTokens>().Protect(account.PublicId);

    private static FormUrlEncodedContent OneClickBody() => new([new("List-Unsubscribe", "One-Click")]);

    private async Task<bool> OptOutAsync(Account account)
        => (await AuthTestSupport.ReloadAsync(factory, account.Id)).NotificationsOptOut;

    private async Task<Account> NewAccountAsync(Action<AccountBuilder>? configure = null)
    {
        TestEnvironment.RequireDatabase();
        return await AuthTestSupport.AddAccountAsync(factory, configure);
    }

    [Fact]
    public async Task AGetWithoutASession_SetsTheOptOut_AndSignsNoOneIn()
    {
        var account = await NewAccountAsync(b => b.WithInterfaceLanguage("it"));
        using var client = Client();

        using var response = await client.GetAsync("/u/" + Token(account), Ct);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.True(await OptOutAsync(account));
        Assert.Null(AuthTestSupport.SessionCookie(response));
        Assert.Empty(await AuthTestSupport.SessionsAsync(factory, account.Id));
        Assert.False(await AuthTestSupport.IsSignedInAsync(client));
        Assert.Contains("no-store", response.Headers.CacheControl?.ToString(), StringComparison.Ordinal);
        var html = await response.Content.ReadAsStringAsync(Ct);
        Assert.Contains("href=\"/it/account/notifications/\"", html, StringComparison.Ordinal);
    }

    private async Task<(FormClient Client, Account Account, DateOnly Stale)> SignedInStaleAsync()
    {
        var stale = factory.Time.TodayInMadrid().AddDays(-40);
        var account = await NewAccountAsync(b => b.WithLastActivityOn(stale));
        var client = Client();
        using var signIn = await AuthTestSupport.SignInAsync(factory, client, account);
        await using var db = factory.CreateDbContext();
        await db.Set<Account>().Where(a => a.Id == account.Id).ExecuteUpdateAsync(
            set => set.SetProperty(a => a.LastActivityOn, stale).SetProperty(a => a.InactivityWarnedOn, stale.AddDays(10)), Ct);
        return (client, account, stale);
    }

    private async Task AssertOptOutButNotActivityAsync(Account account, DateOnly stale)
    {
        var after = await AuthTestSupport.ReloadAsync(factory, account.Id);
        Assert.True(after.NotificationsOptOut);
        Assert.Equal(stale, after.LastActivityOn);
        Assert.Equal(stale.AddDays(10), after.InactivityWarnedOn);
    }

    [Fact]
    public async Task ASignedInGet_OnTheUnsubscribePage_SetsTheOptOutButIsNotActivity()
    {
        var (client, account, stale) = await SignedInStaleAsync();
        using var _ = client;

        using var get = await client.GetAsync("/u/" + Token(account), Ct);

        Assert.Equal(HttpStatusCode.OK, get.StatusCode);
        await AssertOptOutButNotActivityAsync(account, stale);
    }

    [Fact]
    public async Task ASignedInPost_OnTheUnsubscribePage_SetsTheOptOutButIsNotActivity()
    {
        var (client, account, stale) = await SignedInStaleAsync();
        using var _ = client;

        using var post = await client.PostRawAsync("/u/" + Token(account), OneClickBody(), Ct);

        Assert.Equal(HttpStatusCode.OK, post.StatusCode);
        await AssertOptOutButNotActivityAsync(account, stale);
    }

    [Fact]
    public async Task AHead_ChangesNothing_ForAValidOrAnInvalidToken()
    {
        var account = await NewAccountAsync();
        using var client = Client();
        var snapshot = await TableSnapshot.CaptureAsync(factory.Database.ConnectionString, factory.CreateDbContext().Model, Ct);

        using var valid = await client.HeadAsync("/u/" + Token(account), Ct);
        using var invalid = await client.HeadAsync("/u/sample", Ct);

        Assert.Equal(HttpStatusCode.OK, valid.StatusCode);
        Assert.Equal(HttpStatusCode.OK, invalid.StatusCode);
        Assert.Contains("no-store", valid.Headers.CacheControl?.ToString(), StringComparison.Ordinal);
        Assert.Contains("no-store", invalid.Headers.CacheControl?.ToString(), StringComparison.Ordinal);
        Assert.False(await OptOutAsync(account));
        await snapshot.AssertNoChangesAsync(Ct);
    }

    [Fact]
    public async Task TheOneClickPost_WithoutAnAntiforgeryToken_SetsTheOptOut()
    {
        var account = await NewAccountAsync();
        using var client = Client();

        using var response = await client.PostRawAsync("/u/" + Token(account), OneClickBody(), Ct);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal(string.Empty, await response.Content.ReadAsStringAsync(Ct));
        Assert.True(await OptOutAsync(account));
        Assert.Null(AuthTestSupport.SessionCookie(response));
        Assert.Empty(await AuthTestSupport.SessionsAsync(factory, account.Id));
    }

    [Fact]
    public async Task Unsubscribing_Twice_ChangesNothingTheSecondTime()
    {
        var account = await NewAccountAsync();
        using var client = Client();
        using var first = await client.GetAsync("/u/" + Token(account), Ct);
        var snapshot = await TableSnapshot.CaptureAsync(factory.Database.ConnectionString, factory.CreateDbContext().Model, Ct);

        using var second = await client.GetAsync("/u/" + Token(account), Ct);
        using var third = await client.PostRawAsync("/u/" + Token(account), OneClickBody(), Ct);

        Assert.Equal(HttpStatusCode.OK, second.StatusCode);
        Assert.Equal(HttpStatusCode.OK, third.StatusCode);
        Assert.True(await OptOutAsync(account));
        await snapshot.AssertNoChangesAsync(Ct);
    }

    [Fact]
    public async Task ABadToken_ChangesNothing_GetShowsTheNeutralPage_PostIsRefused()
    {
        var account = await NewAccountAsync();
        var valid = Token(account);
        var otherPurpose = factory.Services.GetRequiredService<IDataProtectionProvider>()
            .CreateProtector("some.other.purpose").Protect(account.PublicId.ToString("N"));
        var tampered = valid[..^2] + (valid[^2] == 'A' ? "B" : "A") + valid[^1];
        var tokens = new[]
        {
            tampered, otherPurpose, "sample", Tokens.NewToken(), account.PublicId.ToString("N"), new string('A', 5000), valid[..(valid.Length / 2)],
        };
        using var client = Client();
        var snapshot = await TableSnapshot.CaptureAsync(factory.Database.ConnectionString, factory.CreateDbContext().Model, Ct);

        foreach (var token in tokens)
        {
            using var get = await client.GetAsync("/u/" + token, Ct);
            using var post = await client.PostRawAsync("/u/" + token, OneClickBody(), Ct);

            Assert.Equal(HttpStatusCode.OK, get.StatusCode);
            Assert.Contains("no-store", get.Headers.CacheControl?.ToString(), StringComparison.Ordinal);
            Assert.Equal(HttpStatusCode.BadRequest, post.StatusCode);
            Assert.Null(AuthTestSupport.SessionCookie(get));
        }

        Assert.False(await OptOutAsync(account));
        await snapshot.AssertNoChangesAsync(Ct);
    }

    [Fact]
    public async Task ATokenOfAnAccountThatNoLongerExists_ChangesNothing()
    {
        var account = await NewAccountAsync();
        var token = Token(account);
        await using (var db = factory.CreateDbContext())
        {
            await db.Set<Account>().Where(a => a.Id == account.Id).ExecuteDeleteAsync(Ct);
        }

        using var client = Client();
        using var get = await client.GetAsync("/u/" + token, Ct);
        using var post = await client.PostRawAsync("/u/" + token, OneClickBody(), Ct);

        Assert.Equal(HttpStatusCode.OK, get.StatusCode);
        Assert.Equal(HttpStatusCode.BadRequest, post.StatusCode);
    }

    [Fact]
    public async Task Resubscribing_WithASession_ClearsTheOptOut()
    {
        var account = await NewAccountAsync();
        using var client = Client();
        using var unsubscribe = await client.GetAsync("/u/" + Token(account), Ct);
        Assert.True(await OptOutAsync(account));
        using var signIn = await AuthTestSupport.SignInAsync(factory, client, account);
        const string page = "/es/account/notifications/";

        using var shown = await client.GetAsync(page, Ct);
        using var response = await client.PostFormAsync(page, [new("optOut", "false")], null, Ct);

        Assert.Equal(HttpStatusCode.OK, shown.StatusCode);
        Assert.Contains("no-store", shown.Headers.CacheControl?.ToString(), StringComparison.Ordinal);
        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        Assert.Contains("no-store", response.Headers.CacheControl?.ToString(), StringComparison.Ordinal);
        Assert.Equal(page, response.Headers.Location?.ToString());
        Assert.False(await OptOutAsync(account));
    }

    [Fact]
    public async Task OptingOut_OnTheNotificationsPage_WorksAndNeedsAnAntiforgeryToken()
    {
        var account = await NewAccountAsync();
        using var client = Client();
        using var signIn = await AuthTestSupport.SignInAsync(factory, client, account);
        const string page = "/es/account/notifications/";

        using var withoutToken = await client.PostFormWithoutTokenAsync(page, [new("optOut", "true")], Ct);
        Assert.False(await OptOutAsync(account));
        using var withToken = await client.PostFormAsync(page, [new("optOut", "true")], null, Ct);

        Assert.Equal(HttpStatusCode.BadRequest, withoutToken.StatusCode);
        Assert.Equal(HttpStatusCode.Redirect, withToken.StatusCode);
        Assert.True(await OptOutAsync(account));
    }

    [Fact]
    public async Task TheNotificationsPage_WithoutASession_RedirectsToSignIn_AndChangesNothing()
    {
        var account = await NewAccountAsync(b => b.WithInterfaceLanguage("en"));
        await using (var db = factory.CreateDbContext())
        {
            await db.Set<Account>().Where(a => a.Id == account.Id)
                .ExecuteUpdateAsync(set => set.SetProperty(a => a.NotificationsOptOut, true), Ct);
        }

        using var client = Client();
        using var get = await client.GetAsync("/en/account/notifications/", Ct);
        var antiforgery = await client.GetTokenAsync("/en/signin/", Ct);
        using var post = await client.PostFormWithoutTokenAsync(
            "/en/account/notifications/", [new("optOut", "false"), new(FormClient.TokenField, antiforgery)], Ct);

        Assert.Equal(HttpStatusCode.Redirect, get.StatusCode);
        Assert.StartsWith("/en/signin/", get.Headers.Location?.ToString(), StringComparison.Ordinal);
        Assert.Equal(HttpStatusCode.Redirect, post.StatusCode);
        Assert.Equal("/en/signin/", post.Headers.Location?.ToString());
        Assert.True(await OptOutAsync(account));
    }

    [Fact]
    public async Task AfterUnsubscribing_ANotificationIsSuppressed_AndItsHeadersPointToTheLink()
    {
        var account = await NewAccountAsync();
        using var scope = factory.Services.CreateScope();
        var links = scope.ServiceProvider.GetRequiredService<EmailLinkFactory>();
        var renderer = factory.Services.GetRequiredService<EmailRenderer>();
        var unsubscribeUrl = links.UnsubscribeUrl(account);
        EmailRequest Notification(Account recipient) => new(
            "preview", EmailKind.Notification, recipient.Email, "Subject", recipient, null, false, null, unsubscribeUrl);

        var before = await renderer.RenderAsync(Notification(account), Ct);
        using var client = Client();
        using var response = await client.GetAsync(new Uri(unsubscribeUrl).AbsolutePath, Ct);
        var optedOut = await AuthTestSupport.ReloadAsync(factory, account.Id);
        var after = await renderer.RenderAsync(Notification(optedOut), Ct);

        Assert.NotNull(before);
        Assert.Equal($"<{unsubscribeUrl}>", before.Headers["List-Unsubscribe"]);
        Assert.Equal("List-Unsubscribe=One-Click", before.Headers["List-Unsubscribe-Post"]);
        Assert.Null(after);
    }
}
