using System.Net;
using System.Text.RegularExpressions;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Mail;
using Xunit;

namespace MotoRefugio.IntegrationTests.Accounts;

public partial class SignupTests(LenientSignInFactory factory) : IClassFixture<LenientSignInFactory>
{
    private const string PostUrl = "/es/signup/";

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private FormClient Client()
    {
        TestEnvironment.RequireDatabase();
        return factory.CreateFormClient();
    }

    private string Pending(string email) => factory.Services.GetRequiredService<PendingSignup>().Protect(email);

    private static string FormUrl(string pending) => PostUrl + "?p=" + Uri.EscapeDataString(pending);

    private static List<KeyValuePair<string, string>> Fields(
        string pending, string pseudonym, bool over18 = true, bool privacy = true, bool terms = true,
        string[]? languages = null, string ui = "es")
    {
        var fields = new List<KeyValuePair<string, string>>
        {
            new("p", pending),
            new("Pseudonym", pseudonym),
            new("InterfaceLanguage", ui),
        };
        fields.AddRange((languages ?? ["es", "en"]).Select(l => new KeyValuePair<string, string>("Languages", l)));
        if (over18)
        {
            fields.Add(new("Over18", "true"));
        }

        if (privacy)
        {
            fields.Add(new("AcceptPrivacy", "true"));
        }

        if (terms)
        {
            fields.Add(new("AcceptTerms", "true"));
        }

        return fields;
    }

    private async Task<int> AccountCountAsync(string email)
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<Account>().CountAsync(a => a.Email.ToLower() == email.ToLower(), Ct);
    }

    private async Task<int> ConsentCountAsync(string email)
    {
        await using var db = factory.CreateDbContext();
        var ids = db.Set<Account>().Where(a => a.Email.ToLower() == email.ToLower()).Select(a => a.Id);
        return await db.Set<ConsentRecord>().CountAsync(c => ids.Contains(c.AccountId), Ct);
    }

    private async Task<int> TotalAccountsAsync()
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<Account>().CountAsync(Ct);
    }

    [Fact]
    public async Task Get_ShowsThreeUntickedConsentBoxesAndLinks_AndOnlyTheHostRole_WhileTheSwitchIsClosed()
    {
        using var client = Client();
        using var response = await client.GetAsync(FormUrl(Pending(Synthetic.Email())), Ct);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var html = await response.Content.ReadAsStringAsync(Ct);
        var boxes = CheckboxTags().Matches(html).Select(m => m.Value)
            .Where(t => !t.Contains("name=\"Languages\"", StringComparison.Ordinal)).ToList();
        Assert.Equal(3, boxes.Count);
        foreach (var name in new[] { "Over18", "AcceptPrivacy", "AcceptTerms" })
        {
            var tag = Assert.Single(boxes, t => t.Contains($"name=\"{name}\"", StringComparison.Ordinal));
            Assert.DoesNotContain("checked", tag, StringComparison.OrdinalIgnoreCase);
        }

        Assert.Contains("href=\"/es/legal/privacy_notice/\"", html, StringComparison.Ordinal);
        Assert.Contains("href=\"/es/legal/terms/\"", html, StringComparison.Ordinal);
        var roles = RoleTags().Matches(html).Select(m => m.Value).ToList();
        var host = Assert.Single(roles);
        Assert.Contains("value=\"host\"", host, StringComparison.Ordinal);
        Assert.Contains("checked", host, StringComparison.OrdinalIgnoreCase);
        Assert.DoesNotContain("value=\"traveller\"", html, StringComparison.Ordinal);
        Assert.DoesNotContain("bike", html, StringComparison.OrdinalIgnoreCase);
        Assert.DoesNotContain("@example.invalid", html, StringComparison.Ordinal);
    }

    [Theory]
    [InlineData("over18")]
    [InlineData("privacy")]
    [InlineData("terms")]
    public async Task Post_MissingAnyConsent_ShowsAnErrorAndCreatesNothing(string missing)
    {
        using var client = Client();
        var email = Synthetic.Email();
        var pending = Pending(email);

        using var response = await client.PostFormAsync(
            FormUrl(pending),
            Fields(pending, Synthetic.Pseudonym(), over18: missing != "over18", privacy: missing != "privacy", terms: missing != "terms"),
            PostUrl,
            Ct);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var html = await response.Content.ReadAsStringAsync(Ct);
        Assert.Contains("role=\"alert\"", html, StringComparison.Ordinal);
        Assert.Equal(0, await AccountCountAsync(email));
        Assert.Equal(0, await ConsentCountAsync(email));
    }

    [Fact]
    public async Task Post_Valid_CreatesAccountAndThreeConsents_SignsInAndShowsAccountPage()
    {
        using var client = Client();
        var email = Synthetic.Email();
        var pseudonym = Synthetic.Pseudonym();
        var pending = Pending(email);

        using var response = await client.PostFormAsync(
            FormUrl(pending),
            [.. Fields(pending, pseudonym, ui: "it"), new("IsTraveller", "true"), new("IsModerator", "true")],
            PostUrl,
            Ct);

        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        Assert.Equal("/it/account/", response.Headers.Location?.OriginalString);
        Assert.NotNull(AuthTestSupport.SessionCookie(response));

        await using var db = factory.CreateDbContext();
        var account = await db.Set<Account>().AsNoTracking().SingleAsync(a => a.Email == email, Ct);
        Assert.False(account.IsTraveller);
        Assert.False(account.IsModerator);
        Assert.NotEqual(Guid.Empty, account.PublicId);
        Assert.Equal("it", account.InterfaceLanguage);
        Assert.Equal(["es", "en"], account.Languages);
        Assert.Equal(DateOnly.FromDateTime(factory.Time.GetUtcNow().UtcDateTime), account.LastActivityOn);

        var consents = await db.Set<ConsentRecord>().AsNoTracking().Where(c => c.AccountId == account.Id).ToListAsync(Ct);
        Assert.Equal(["age_18_plus", "privacy_notice", "terms"], consents.Select(c => c.Kind).Order(StringComparer.Ordinal));
        Assert.All(consents, c => Assert.NotEqual(default, c.AcceptedAt));
        Assert.Null(consents.Single(c => c.Kind == "age_18_plus").LegalTextVersionId);
        foreach (var document in new[] { "privacy_notice", "terms" })
        {
            var current = await db.Set<LegalTextVersion>().AsNoTracking().Where(v => v.Document == document)
                .OrderByDescending(v => v.PublishedOn).ThenByDescending(v => v.Id).Select(v => v.Id).FirstAsync(Ct);
            Assert.Equal(current, consents.Single(c => c.Kind == document).LegalTextVersionId);
        }

        using var page = await client.GetAsync("/it/account/", Ct);
        Assert.Equal(HttpStatusCode.OK, page.StatusCode);
        Assert.Contains(pseudonym, await page.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);
    }

    [Fact]
    public async Task Post_DuplicatePseudonym_IgnoringCase_IsRefused()
    {
        using var client = Client();
        var existing = await AuthTestSupport.AddAccountAsync(factory, b => b.WithPseudonym("Rider-ABC" + Guid.NewGuid().ToString("N")[..6]));
        var email = Synthetic.Email();
        var pending = Pending(email);

        using var response = await client.PostFormAsync(
            FormUrl(pending), Fields(pending, existing.Pseudonym.ToLowerInvariant()), PostUrl, Ct);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal(0, await AccountCountAsync(email));
    }

    [Theory]
    [InlineData("rider@home")]
    [InlineData("612345678")]
    [InlineData("+34 612 34 56 78")]
    [InlineData("612-345-678")]
    [InlineData("ab")]
    [InlineData("abcdefghijklmnopqrstuvwxyzabcde")]
    [InlineData("")]
    [InlineData("   ")]
    public async Task Post_BadPseudonym_IsRefused(string pseudonym)
    {
        using var client = Client();
        var email = Synthetic.Email();
        var pending = Pending(email);

        using var response = await client.PostFormAsync(FormUrl(pending), Fields(pending, pseudonym), PostUrl, Ct);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal(0, await AccountCountAsync(email));
    }

    [Theory]
    [InlineData("xx")]
    [InlineData("es,xx")]
    public async Task Post_UnknownLanguage_IsRefused(string languages)
    {
        using var client = Client();
        var email = Synthetic.Email();
        var pending = Pending(email);

        using var response = await client.PostFormAsync(
            FormUrl(pending), Fields(pending, Synthetic.Pseudonym(), languages: languages.Split(',')), PostUrl, Ct);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal(0, await AccountCountAsync(email));
    }

    [Fact]
    public async Task Post_NoLanguage_IsRefused()
    {
        using var client = Client();
        var email = Synthetic.Email();
        var pending = Pending(email);

        using var response = await client.PostFormAsync(
            FormUrl(pending), Fields(pending, Synthetic.Pseudonym(), languages: []), PostUrl, Ct);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal(0, await AccountCountAsync(email));
    }

    [Fact]
    public async Task Post_UnsupportedInterfaceLanguage_IsRefused()
    {
        using var client = Client();
        var email = Synthetic.Email();
        var pending = Pending(email);

        using var response = await client.PostFormAsync(
            FormUrl(pending), Fields(pending, Synthetic.Pseudonym(), ui: "fr"), PostUrl, Ct);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal(0, await AccountCountAsync(email));
    }

    [Fact]
    public async Task Post_ExistingEmail_IncludingOtherCase_CreatesNothingAndRedirectsToSignIn()
    {
        using var client = Client();
        var existing = await AuthTestSupport.AddAccountAsync(factory);
        var pending = Pending(existing.Email.ToUpperInvariant());

        using var response = await client.PostFormAsync(
            FormUrl(pending), Fields(pending, Synthetic.Pseudonym()), PostUrl, Ct);

        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        Assert.Equal("/es/signin/", response.Headers.Location?.OriginalString);
        Assert.Equal(1, await AccountCountAsync(existing.Email));
        Assert.Null(AuthTestSupport.SessionCookie(response));
    }

    [Fact]
    public async Task Post_BadPseudonymWithAllConsentsTicked_RerendersConsentBoxesUnticked()
    {
        using var client = Client();
        var pending = Pending(Synthetic.Email());

        using var response = await client.PostFormAsync(FormUrl(pending), Fields(pending, "ab"), PostUrl, Ct);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var html = await response.Content.ReadAsStringAsync(Ct);
        var boxes = CheckboxTags().Matches(html).Select(m => m.Value)
            .Where(t => !t.Contains("name=\"Languages\"", StringComparison.Ordinal)).ToList();
        Assert.Equal(3, boxes.Count);
        Assert.All(boxes, t => Assert.DoesNotContain("checked", t, StringComparison.OrdinalIgnoreCase));
    }

    [Fact]
    public async Task Post_WhenAlreadySignedIn_RedirectsToAccountAndCreatesNothing()
    {
        using var client = Client();
        var me = await AuthTestSupport.AddAccountAsync(factory);
        using var signIn = await AuthTestSupport.SignInAsync(factory, client, me);
        Assert.Equal(HttpStatusCode.Redirect, signIn.StatusCode);
        var email = Synthetic.Email();
        var pending = Pending(email);

        using var response = await client.PostFormAsync("/es/account/edit/", Fields(pending, Synthetic.Pseudonym()), PostUrl, Ct);

        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        Assert.Equal("/es/account/", response.Headers.Location?.OriginalString);
        Assert.Equal(0, await AccountCountAsync(email));
    }

    [Theory]
    [InlineData("")]
    [InlineData("not-a-protected-value")]
    public async Task MissingOrTamperedPending_RedirectsToSignIn_OnGetAndPost(string pending)
    {
        using var client = Client();
        var before = await TotalAccountsAsync();

        using var get = await client.GetAsync(PostUrl + "?p=" + Uri.EscapeDataString(pending), Ct);
        Assert.Equal(HttpStatusCode.Redirect, get.StatusCode);
        Assert.Equal("/es/signin/", get.Headers.Location?.OriginalString);

        var valid = Pending(Synthetic.Email());
        using var post = await client.PostFormAsync(FormUrl(valid), Fields(pending, Synthetic.Pseudonym()), PostUrl, Ct);
        Assert.Equal(HttpStatusCode.Redirect, post.StatusCode);
        Assert.Equal("/es/signin/", post.Headers.Location?.OriginalString);
        Assert.Equal(before, await TotalAccountsAsync());
    }

    [Fact]
    public async Task Post_WithoutAntiforgeryToken_IsRejected()
    {
        using var client = Client();
        var email = Synthetic.Email();
        var pending = Pending(email);

        using var response = await client.PostFormWithoutTokenAsync(PostUrl, Fields(pending, Synthetic.Pseudonym()), Ct);

        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        Assert.Equal(0, await AccountCountAsync(email));
    }

    [Fact]
    public async Task EndToEnd_UnknownEmailSignIn_LinkLeadsToSignup_ThenAccountPage()
    {
        using var client = Client();
        var email = Synthetic.Email();
        var pseudonym = Synthetic.Pseudonym();

        using var request = await client.PostFormAsync(
            "/es/signin/", [new("Email", email), new("Next", string.Empty)], null, Ct);
        Assert.Equal(HttpStatusCode.OK, request.StatusCode);

        var outbox = factory.Services.GetRequiredService<InMemoryEmailSender>();
        var message = Assert.Single(outbox.Sent, m => m.To.Mailboxes.Any(b => b.Address == email));
        var token = LinkToken().Match(message.HtmlBody ?? message.TextBody ?? string.Empty).Groups[1].Value;
        Assert.NotEmpty(token);

        using var link = await client.GetAsync("/s/" + token, Ct);
        Assert.Equal(HttpStatusCode.Redirect, link.StatusCode);
        var signupUrl = link.Headers.Location!.OriginalString;
        Assert.StartsWith("/es/signup/?p=", signupUrl, StringComparison.Ordinal);
        var pending = Uri.UnescapeDataString(signupUrl["/es/signup/?p=".Length..]);

        using var done = await client.PostFormAsync(signupUrl, Fields(pending, pseudonym), PostUrl, Ct);
        Assert.Equal(HttpStatusCode.Redirect, done.StatusCode);

        using var page = await client.GetAsync("/es/account/", Ct);
        Assert.Equal(HttpStatusCode.OK, page.StatusCode);
        Assert.Contains(pseudonym, await page.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);
    }

    [GeneratedRegex(@"<input\b[^>]*type=""checkbox""[^>]*>", RegexOptions.IgnoreCase, matchTimeoutMilliseconds: 2000)]
    private static partial Regex CheckboxTags();

    [GeneratedRegex(@"<input\b[^>]*type=""radio""[^>]*name=""Role""[^>]*>", RegexOptions.IgnoreCase, matchTimeoutMilliseconds: 2000)]
    private static partial Regex RoleTags();

    [GeneratedRegex(@"/s/([A-Za-z0-9_-]+)", RegexOptions.None, matchTimeoutMilliseconds: 2000)]
    private static partial Regex LinkToken();
}

public class SignupWithoutLegalTextTests(LenientSignInFactory factory) : IClassFixture<LenientSignInFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    [Fact]
    public async Task Post_WithNoCurrentLegalText_FailsClosedAndCreatesNothing()
    {
        TestEnvironment.RequireDatabase();
        using var client = factory.CreateFormClient();
        var email = Synthetic.Email();
        var pending = factory.Services.GetRequiredService<PendingSignup>().Protect(email);
        var url = "/es/signup/?p=" + Uri.EscapeDataString(pending);
        await using (var db = factory.CreateDbContext())
        {
            await db.Set<LegalTextVersion>().Where(v => v.Document == "terms").ExecuteDeleteAsync(Ct);
        }

        using var response = await client.PostFormAsync(
            url,
            [
                new("p", pending), new("Pseudonym", Synthetic.Pseudonym()), new("InterfaceLanguage", "es"),
                new("Languages", "es"), new("Over18", "true"), new("AcceptPrivacy", "true"), new("AcceptTerms", "true"),
            ],
            "/es/signup/",
            Ct);

        Assert.Equal(HttpStatusCode.ServiceUnavailable, response.StatusCode);
        await using var check = factory.CreateDbContext();
        Assert.False(await check.Set<Account>().AnyAsync(a => a.Email == email, Ct));
    }
}

public class SignupExpiryTests(LenientSignInFactory factory) : IClassFixture<LenientSignInFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    [Fact]
    public async Task ExpiredPending_RedirectsToSignIn_OnGetAndPost_AndCreatesNothing()
    {
        TestEnvironment.RequireDatabase();
        using var client = factory.CreateFormClient();
        var email = Synthetic.Email();
        var pending = factory.Services.GetRequiredService<PendingSignup>().Protect(email);
        var url = "/es/signup/?p=" + Uri.EscapeDataString(pending);
        using var fresh = await client.GetAsync(url, Ct);
        Assert.Equal(HttpStatusCode.OK, fresh.StatusCode);
        var token = await client.GetTokenAsync(url, Ct);

        factory.Time.Advance(PendingSignup.Lifetime + TimeSpan.FromMinutes(1));

        using var get = await client.GetAsync(url, Ct);
        Assert.Equal(HttpStatusCode.Redirect, get.StatusCode);
        Assert.Equal("/es/signin/", get.Headers.Location?.OriginalString);

        using var post = await client.PostFormWithoutTokenAsync(
            "/es/signup/",
            [
                new("p", pending), new("Pseudonym", Synthetic.Pseudonym()), new("InterfaceLanguage", "es"),
                new("Languages", "es"), new("Over18", "true"), new("AcceptPrivacy", "true"), new("AcceptTerms", "true"),
                new(FormClient.TokenField, token),
            ],
            Ct);
        Assert.Equal(HttpStatusCode.Redirect, post.StatusCode);
        Assert.Equal("/es/signin/", post.Headers.Location?.OriginalString);

        await using var db = factory.CreateDbContext();
        Assert.False(await db.Set<Account>().AnyAsync(a => a.Email == email, Ct));
    }
}
