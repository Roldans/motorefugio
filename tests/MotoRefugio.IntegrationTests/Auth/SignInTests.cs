using System.Net;
using System.Text.RegularExpressions;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Options;
using MimeKit;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Configuration;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Domain;
using MotoRefugio.Web.Mail;
using Xunit;

namespace MotoRefugio.IntegrationTests.Auth;

public partial class SignInTests(LenientSignInFactory factory) : IClassFixture<LenientSignInFactory>
{
    private const string FormUrl = "/es/signin/";

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private InMemoryEmailSender Outbox => factory.Services.GetRequiredService<InMemoryEmailSender>();

    private FormClient Client()
    {
        TestEnvironment.RequireDatabase();
        return factory.CreateFormClient();
    }

    private static Task<HttpResponseMessage> Request(FormClient client, string email)
        => client.PostFormAsync(FormUrl, [new("Email", email), new("Next", string.Empty)], null, Ct);

    private List<MimeMessage> MessagesTo(string email)
        => [.. Outbox.Sent.Where(m => m.To.Mailboxes.Any(b => string.Equals(b.Address, email, StringComparison.OrdinalIgnoreCase)))];

    private static string BodyOf(MimeMessage message) => message.HtmlBody ?? message.TextBody ?? string.Empty;

    private static string TokenIn(MimeMessage message)
    {
        var match = LinkToken().Match(BodyOf(message));
        Assert.True(match.Success, "The email holds no sign-in link.");
        return match.Groups[1].Value;
    }

    [Fact]
    public async Task KnownAndUnknownEmail_GetTheSameResponse()
    {
        using var client = Client();
        var known = await AuthTestSupport.AddAccountAsync(factory);
        var unknown = Synthetic.Email();

        using var forKnown = await Request(client, known.Email);
        using var forUnknown = await Request(client, unknown);

        Assert.Equal(HttpStatusCode.OK, forKnown.StatusCode);
        Assert.Equal(forKnown.StatusCode, forUnknown.StatusCode);
        Assert.Equal(forKnown.Content.Headers.ContentType, forUnknown.Content.Headers.ContentType);
        Assert.Equal(forKnown.Headers.Location, forUnknown.Headers.Location);
        Assert.Equal(await forKnown.Content.ReadAsStringAsync(Ct), await forUnknown.Content.ReadAsStringAsync(Ct));
    }

    [Fact]
    public async Task EachRequest_SendsExactlyOneMagicLinkEmail()
    {
        using var client = Client();
        var known = await AuthTestSupport.AddAccountAsync(factory);
        var unknown = Synthetic.Email();

        using var r1 = await Request(client, known.Email);
        using var r2 = await Request(client, unknown);

        foreach (var address in new[] { known.Email, unknown })
        {
            var message = Assert.Single(MessagesTo(address));
            Assert.False(string.IsNullOrWhiteSpace(message.Subject));
            Assert.Contains("https://localhost/s/", BodyOf(message), StringComparison.Ordinal);
            Assert.True(Tokens.IsWellFormed(TokenIn(message)));
        }
    }

    [Fact]
    public async Task KnownEmail_LinkSignsTheAccountIn_AndUnknownEmailLinkLeadsToSignup()
    {
        using var client = Client();
        var known = await AuthTestSupport.AddAccountAsync(factory);
        var unknown = Synthetic.Email();
        using var r1 = await Request(client, known.Email);
        using var r2 = await Request(client, unknown);

        using var knownPage = await client.GetAsync("/s/" + TokenIn(Assert.Single(MessagesTo(known.Email))), Ct);
        using var unknownPage = await client.GetAsync("/s/" + TokenIn(Assert.Single(MessagesTo(unknown))), Ct);

        Assert.Equal(HttpStatusCode.Redirect, knownPage.StatusCode);
        Assert.Equal("/es/", knownPage.Headers.Location?.OriginalString);
        Assert.NotNull(AuthTestSupport.SessionCookie(knownPage));
        Assert.Equal(HttpStatusCode.Redirect, unknownPage.StatusCode);
        Assert.StartsWith("/es/signup/?p=", unknownPage.Headers.Location?.OriginalString, StringComparison.Ordinal);
    }

    [Fact]
    public async Task UnknownEmail_CreatesNoAccount()
    {
        using var client = Client();
        var unknown = Synthetic.Email();
        await using var before = factory.CreateDbContext();
        var count = await before.Set<Account>().CountAsync(Ct);

        using var response = await Request(client, unknown);

        await using var after = factory.CreateDbContext();
        Assert.Equal(count, await after.Set<Account>().CountAsync(Ct));
        Assert.False(await after.Set<Account>().AnyAsync(a => a.Email == unknown, Ct));
    }

    [Fact]
    public async Task InvalidEmail_ShowsTheFormAgainAndSendsNothing()
    {
        using var client = Client();
        var sent = Outbox.Sent.Count;

        using var response = await Request(client, "not-an-email");

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Contains("role=\"alert\"", await response.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);
        Assert.Equal(sent, Outbox.Sent.Count);
    }

    [Fact]
    public async Task PerEmailLimit_StopsTheEmailsButNotTheResponse_UntilTheWindowPasses()
    {
        using var client = Client();
        var limit = factory.Services.GetRequiredService<IOptions<RateLimitingOptions>>().Value;
        var account = await AuthTestSupport.AddAccountAsync(factory);
        var other = await AuthTestSupport.AddAccountAsync(factory);
        string? firstBody = null;

        for (var i = 0; i < limit.SignInPerEmailPermits + 2; i++)
        {
            using var response = await Request(client, account.Email);
            Assert.Equal(HttpStatusCode.OK, response.StatusCode);
            var body = await response.Content.ReadAsStringAsync(Ct);
            firstBody ??= body;
            Assert.Equal(firstBody, body);
        }

        Assert.Equal(limit.SignInPerEmailPermits, MessagesTo(account.Email).Count);

        using var otherResponse = await Request(client, other.Email);
        Assert.Single(MessagesTo(other.Email));

        factory.Time.Advance(TimeSpan.FromMinutes(limit.SignInPerEmailWindowMinutes + 1));
        using var later = await Request(client, account.Email);
        Assert.Equal(limit.SignInPerEmailPermits + 1, MessagesTo(account.Email).Count);
    }

    [Fact]
    public async Task AbuseLog_HoldsOnlyThirtyTwoByteKeyedHashes()
    {
        using var client = Client();
        var email = Synthetic.Email();
        var key = factory.Services.GetRequiredService<IOptions<SecurityOptions>>().Value.AbuseKey!;
        await using var before = factory.CreateDbContext();
        var existing = await before.Set<AbuseLogEntry>().CountAsync(Ct);

        using var response = await Request(client, email);

        await using var db = factory.CreateDbContext();
        var rows = await db.Set<AbuseLogEntry>().AsNoTracking().OrderBy(e => e.Id).Skip(existing).ToListAsync(Ct);
        Assert.Equal(2, rows.Count);
        Assert.All(rows, r =>
        {
            Assert.Equal(32, r.KeyHash.Length);
            Assert.Equal("signin_request", r.Kind);
            Assert.NotEqual(System.Text.Encoding.UTF8.GetBytes(email), r.KeyHash);
        });
        Assert.Single(rows, r => r.KeyHash.AsSpan().SequenceEqual(Tokens.HashKey(key, email)));
    }

    [Fact]
    public async Task RenderedPages_NeverEchoTheSubmittedEmail()
    {
        using var client = Client();
        var email = Synthetic.Email();

        using var response = await Request(client, email);

        Assert.DoesNotContain(email, await response.Content.ReadAsStringAsync(Ct), StringComparison.OrdinalIgnoreCase);
    }

    [GeneratedRegex(@"https://localhost/s/([A-Za-z0-9_-]{43})", RegexOptions.CultureInvariant, matchTimeoutMilliseconds: 2000)]
    private static partial Regex LinkToken();
}

public class SignInIpLimitTests(StrictSignInFactory factory) : IClassFixture<StrictSignInFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    [Fact]
    public async Task FourthPostFromOneAddressIsRefused_ButPagesStillLoad()
    {
        TestEnvironment.RequireDatabase();
        using var client = factory.CreateFormClient();
        var statuses = new List<HttpStatusCode>();

        for (var i = 0; i < 4; i++)
        {
            using var response = await client.PostFormAsync(
                "/es/signin/", [new("Email", Synthetic.Email()), new("Next", string.Empty)], null, Ct);
            statuses.Add(response.StatusCode);
        }

        Assert.Equal([HttpStatusCode.OK, HttpStatusCode.OK, HttpStatusCode.OK, HttpStatusCode.TooManyRequests], statuses);
        for (var i = 0; i < 5; i++)
        {
            using var page = await client.GetAsync("/es/signin/", Ct);
            Assert.Equal(HttpStatusCode.OK, page.StatusCode);
        }
    }
}
