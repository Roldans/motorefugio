using System.Net;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Mail;
using Xunit;

namespace MotoRefugio.IntegrationTests.Constitution;

// An email sign-in link is single use, lasts 7 days and signs in only its recipient (FR-055, C8).
[Trait("Category", "Constitution")]
public class EmailSignInLinkTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private FormClient Client()
    {
        TestEnvironment.RequireDatabase();
        return factory.CreateFormClient();
    }

    private async Task<ConsumeResult> ConsumeAsync(string token)
    {
        using var scope = factory.Services.CreateScope();
        return await scope.ServiceProvider.GetRequiredService<SignInLinkService>().ConsumeAsync(token, Ct);
    }

    private async Task<T> WithFactoryAsync<T>(Func<EmailLinkFactory, Task<T>> action)
    {
        using var scope = factory.Services.CreateScope();
        return await action(scope.ServiceProvider.GetRequiredService<EmailLinkFactory>());
    }

    private static (string, string, bool, bool, DateOnly, DateOnly?) Summary(Account a)
        => (a.Email, a.Pseudonym, a.IsModerator, a.NotificationsOptOut, a.LastActivityOn, a.InactivityWarnedOn);

    private async Task<List<SignInLink>> LinkRowsAsync(long accountId)
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<SignInLink>().AsNoTracking().Where(l => l.AccountId == accountId).ToListAsync(Ct);
    }

    [Fact]
    public async Task AnEmailLink_WorksOnce_ThenTheSecondUseSignsNoOneIn()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        var token = await AuthTestSupport.CreateLinkAsync(factory, account, SignInKinds.EmailLink);
        using var first = Client();
        using var second = Client();

        using var used = await first.GetAsync("/s/" + token, Ct);
        using var reused = await second.GetAsync("/s/" + token, Ct);

        Assert.Equal(HttpStatusCode.Redirect, used.StatusCode);
        Assert.NotNull(AuthTestSupport.SessionCookie(used));
        Assert.Equal(HttpStatusCode.OK, reused.StatusCode);
        Assert.Null(AuthTestSupport.SessionCookie(reused));
        Assert.False(await AuthTestSupport.IsSignedInAsync(second));
        var session = Assert.Single(await AuthTestSupport.SessionsAsync(factory, account.Id));
        Assert.Equal(SignInKinds.EmailLink, session.SignInKind);
    }

    [Fact]
    public async Task AnEmailLink_IsAcceptedAt7DaysMinus1s_AndRejectedAt7DaysAndAfter()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        var accepted = await AuthTestSupport.CreateLinkAsync(factory, account, SignInKinds.EmailLink);
        var atTheLimit = await AuthTestSupport.CreateLinkAsync(factory, account, SignInKinds.EmailLink);
        var after = await AuthTestSupport.CreateLinkAsync(factory, account, SignInKinds.EmailLink);

        factory.Time.Advance(TimeSpan.FromDays(7) - TimeSpan.FromSeconds(1));
        Assert.True((await ConsumeAsync(accepted)).Succeeded);

        factory.Time.Advance(TimeSpan.FromSeconds(1));
        Assert.False((await ConsumeAsync(atTheLimit)).Succeeded);

        factory.Time.Advance(TimeSpan.FromSeconds(1));
        Assert.False((await ConsumeAsync(after)).Succeeded);
        using var client = Client();
        using var page = await client.GetAsync("/s/" + after, Ct);
        Assert.Equal(HttpStatusCode.OK, page.StatusCode);
        Assert.Null(AuthTestSupport.SessionCookie(page));
    }

    [Fact]
    public async Task AnEmailLink_SignsInOnlyItsRecipient_EvenWhenAnotherAccountIsSignedIn()
    {
        TestEnvironment.RequireDatabase();
        var other = await AuthTestSupport.AddAccountAsync(factory);
        var recipient = await AuthTestSupport.AddAccountAsync(factory);
        using var client = Client();
        using var otherSignIn = await AuthTestSupport.SignInAsync(factory, client, other);
        Assert.True(await AuthTestSupport.IsSignedInAsync(client));
        var otherBefore = await AuthTestSupport.ReloadAsync(factory, other.Id);
        var token = await AuthTestSupport.CreateLinkAsync(factory, recipient, SignInKinds.EmailLink);

        using var response = await client.GetAsync("/s/" + token, Ct);

        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        var cookie = AuthTestSupport.SessionCookie(response);
        Assert.NotNull(cookie);
        var key = AuthTestSupport.SessionKeyFromCookie(factory, cookie.Value.Value!);
        var rows = await AuthTestSupport.SessionsAsync(factory);
        var current = Assert.Single(rows, r => r.Key == key);
        Assert.Equal(recipient.Id, current.AccountId);
        Assert.Equal(recipient.PublicId.ToString(), AuthTestSupport.ReadTicket(factory, current).Principal.FindFirst(AuthClaims.PublicId)?.Value);
        var otherAfter = await AuthTestSupport.ReloadAsync(factory, other.Id);
        Assert.Equal(Summary(otherBefore), Summary(otherAfter));
    }

    [Fact]
    public async Task AnEmailLink_ToAModerator_GivesNoModeratorRights()
    {
        TestEnvironment.RequireDatabase();
        var moderator = await AuthTestSupport.AddAccountAsync(factory, b => b.AsModerator());
        var token = await AuthTestSupport.CreateLinkAsync(factory, moderator, SignInKinds.EmailLink);
        using var client = Client();

        using var response = await client.GetAsync("/s/" + token, Ct);

        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        var row = Assert.Single(await AuthTestSupport.SessionsAsync(factory, moderator.Id));
        var principal = AuthTestSupport.ReadTicket(factory, row).Principal;
        Assert.False(AuthClaims.IsModerator(principal));
        Assert.Equal(SignInKinds.EmailLink, AuthClaims.GetSignInKind(principal));
    }

    [Fact]
    public async Task TheFactory_SiteLink_StoresAnEmailLinkRowForSevenDays_AndReturnsAnAbsoluteSignInUrl()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory);

        var url = await WithFactoryAsync(f => f.SiteLinkAsync(account, "/es/", Ct));

        var uri = new Uri(url);
        Assert.Equal("https://localhost", uri.GetLeftPart(UriPartial.Authority));
        Assert.StartsWith("/s/", uri.AbsolutePath, StringComparison.Ordinal);
        var row = Assert.Single(await LinkRowsAsync(account.Id));
        Assert.Equal(SignInKinds.EmailLink, row.Kind);
        Assert.Equal("/es/", row.TargetPath);
        Assert.Equal(factory.Time.GetUtcNow().AddDays(7), row.ExpiresAt);
        Assert.Null(row.UsedAt);
        using var client = Client();
        using var response = await client.GetAsync(uri.AbsolutePath, Ct);
        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        Assert.Equal("/es/", response.Headers.Location?.ToString());
    }

    [Fact]
    public async Task TheFactory_RejectsATargetThatIsNotAnInternalPath()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory);

        foreach (var target in new[] { "https://evil.example/es/", "//evil.example/", "/xx/", string.Empty })
        {
            await Assert.ThrowsAsync<ArgumentException>(() => WithFactoryAsync(f => f.SiteLinkAsync(account, target, Ct)));
        }

        Assert.Empty(await LinkRowsAsync(account.Id));
    }

    [Fact]
    public async Task TheFactory_LegalUnsubscribeAndModeratorUrls_AreNotSignInLinksAndStoreNothing()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory, b => b.AsModerator());

        var urls = await WithFactoryAsync(f => Task.FromResult(new[]
        {
            f.LegalUrl("it", "privacy_notice"),
            f.UnsubscribeUrl(account),
            f.ModeratorUrl("/es/moderation/"),
        }));

        Assert.Equal("https://localhost/it/legal/privacy_notice/", urls[0]);
        Assert.StartsWith("https://localhost/u/", urls[1], StringComparison.Ordinal);
        Assert.Equal("https://localhost/es/moderation/", urls[2]);
        Assert.All(urls, u => Assert.DoesNotContain("/s/", new Uri(u).AbsolutePath, StringComparison.Ordinal));
        Assert.Empty(await LinkRowsAsync(account.Id));
        await Assert.ThrowsAsync<ArgumentException>(() => WithFactoryAsync(f => Task.FromResult(f.LegalUrl("xx", "terms"))));
        await Assert.ThrowsAsync<ArgumentException>(() => WithFactoryAsync(f => Task.FromResult(f.LegalUrl("es", "../terms"))));
        await Assert.ThrowsAsync<ArgumentException>(() => WithFactoryAsync(f => Task.FromResult(f.ModeratorUrl("https://evil.example/"))));
    }
}
