using System.Net;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using MimeKit;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Listings;
using MotoRefugio.Web.Mail;
using Xunit;

namespace MotoRefugio.IntegrationTests.Moderation;

public class ListingModerationTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private const string PendingUrl = "/es/mod/listings/pending/";

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private InMemoryEmailSender Outbox => factory.Services.GetRequiredService<InMemoryEmailSender>();

    private static bool SentTo(MimeMessage m, Account account) => m.To.Mailboxes.Any(b => b.Address == account.Email);

    private async Task<(FormClient Client, Account Host, Listing Listing)> ArrangeAsync(string status = ListingStatuses.Pending)
    {
        TestEnvironment.RequireDatabase();
        var moderator = await AuthTestSupport.AddAccountAsync(factory, b => b.AsModerator());
        var host = await AuthTestSupport.AddAccountAsync(factory);
        var city = await ListingTestSupport.AddCityAsync(factory);
        var listing = ListingTestSupport.NewListing(host.Id, city.Id, l =>
        {
            l.Status = status;
            l.HouseRules = "Shoes off. Quiet after ten.";
        });
        await ListingTestSupport.InsertAsync(factory, listing);
        var client = factory.CreateFormClient();
        using var signIn = await AuthTestSupport.SignInAsync(factory, client, moderator);
        Assert.NotNull(AuthTestSupport.SessionCookie(signIn));
        return (client, host, listing);
    }

    private async Task<Listing> ReloadAsync(long id)
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<Listing>().AsNoTracking().SingleAsync(l => l.Id == id, Ct);
    }

    private async Task<List<ModeratorDecision>> DecisionsAsync(Account host)
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<ModeratorDecision>().AsNoTracking().Where(d => d.SubjectPublicId == host.PublicId).ToListAsync(Ct);
    }

    private static string TokenFor(Listing listing) => ListingModerationService.ReviewToken(listing.CityId, listing.HouseRules);

    private static Task<HttpResponseMessage> RejectAsync(FormClient client, Listing listing, string? reason, string? token = null)
    {
        var fields = new List<KeyValuePair<string, string>> { new("reviewToken", token ?? TokenFor(listing)) };
        if (reason is not null)
        {
            fields.Add(new("reason", reason));
        }

        return client.PostFormAsync(PendingUrl, fields, $"/es/mod/listings/{listing.Id}/reject/", Ct);
    }

    private static Task<HttpResponseMessage> ApproveAsync(FormClient client, Listing listing, string? token = null)
        => client.PostFormAsync(
            PendingUrl, [new("reviewToken", token ?? TokenFor(listing))], $"/es/mod/listings/{listing.Id}/approve/", Ct);

    [Fact]
    public async Task PendingQueue_ListsTheListing_WithTheHouseRulesInADistinctElement()
    {
        var (client, host, listing) = await ArrangeAsync();
        using var disposeClient = client;

        using var response = await client.GetAsync(PendingUrl, Ct);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var html = await response.Content.ReadAsStringAsync(Ct);
        Assert.Contains(host.Pseudonym, html, StringComparison.Ordinal);
        Assert.Contains("<mark class=\"house-rules\">Shoes off. Quiet after ten.</mark>", html, StringComparison.Ordinal);
        Assert.Contains($"/es/mod/listings/{listing.Id}/approve/", html, StringComparison.Ordinal);
        Assert.Contains($"name=\"reviewToken\" value=\"{TokenFor(listing)}\"", html, StringComparison.Ordinal);
        Assert.DoesNotContain(host.Email, html, StringComparison.Ordinal);
    }

    [Fact]
    public async Task PendingQueue_EncodesTheHouseRules()
    {
        var (client, _, listing) = await ArrangeAsync();
        using var disposeClient = client;
        await using (var db = factory.CreateDbContext())
        {
            await db.Set<Listing>().Where(l => l.Id == listing.Id)
                .ExecuteUpdateAsync(u => u.SetProperty(l => l.HouseRules, "<script>x</script>"), Ct);
        }

        using var response = await client.GetAsync(PendingUrl, Ct);

        var html = await response.Content.ReadAsStringAsync(Ct);
        Assert.DoesNotContain("<script>x</script>", html, StringComparison.Ordinal);
        Assert.Contains("&lt;script&gt;x&lt;/script&gt;", html, StringComparison.Ordinal);
    }

    [Theory]
    [InlineData("")]
    [InlineData("   ")]
    [InlineData(null)]
    public async Task Reject_WithABlankReason_IsRefused_AndWritesNothing(string? reason)
    {
        var (client, host, listing) = await ArrangeAsync();
        using var disposeClient = client;

        using var response = await RejectAsync(client, listing, reason);

        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        Assert.Contains("role=\"alert\"", await response.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);
        Assert.Equal(ListingStatuses.Pending, (await ReloadAsync(listing.Id)).Status);
        Assert.Empty(await DecisionsAsync(host));
        Assert.DoesNotContain(Outbox.Sent, m => SentTo(m, host));
    }

    [Fact]
    public async Task Approve_ChangesTheStatus_WritesOneDecision_AndSendsE04()
    {
        var (client, host, listing) = await ArrangeAsync();
        using var disposeClient = client;

        using var response = await ApproveAsync(client, listing);

        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        Assert.Equal(ListingStatuses.Approved, (await ReloadAsync(listing.Id)).Status);
        var decision = Assert.Single(await DecisionsAsync(host));
        Assert.Equal(ModeratorActions.Approve, decision.Action);
        Assert.Equal(host.PublicId, decision.SubjectPublicId);
        Assert.Equal(host.Pseudonym, decision.TargetLabel);
        Assert.Null(decision.Reason);
        var mail = Assert.Single(Outbox.Sent, m => SentTo(m, host));
        Assert.True(mail.Headers.Contains("List-Unsubscribe"));
        Assert.Contains("/u/", mail.HtmlBody, StringComparison.Ordinal);
    }

    [Fact]
    public async Task Reject_WithAReason_ChangesTheStatus_WritesOneDecision_AndSendsE05WithTheReason()
    {
        var (client, host, listing) = await ArrangeAsync();
        using var disposeClient = client;
        const string Reason = "Please describe the space in more detail.";

        using var response = await RejectAsync(client, listing, "  " + Reason + "  ");

        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        var stored = await ReloadAsync(listing.Id);
        Assert.Equal(ListingStatuses.Rejected, stored.Status);
        Assert.Equal(Reason, stored.RejectionReason);
        var decision = Assert.Single(await DecisionsAsync(host));
        Assert.Equal(ModeratorActions.Reject, decision.Action);
        Assert.Equal(Reason, decision.Reason);
        Assert.Equal(host.PublicId, decision.SubjectPublicId);
        var mail = Assert.Single(Outbox.Sent, m => SentTo(m, host));
        Assert.Contains(Reason, mail.HtmlBody, StringComparison.Ordinal);
        Assert.False(mail.Headers.Contains("List-Unsubscribe"));
    }

    [Fact]
    public async Task Reject_WithAReasonOverTheCap_IsRefused_AndWritesNothing()
    {
        var (client, host, listing) = await ArrangeAsync();
        using var disposeClient = client;

        using var response = await RejectAsync(client, listing, new string('x', ListingModerationService.MaxReasonLength + 1));

        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        Assert.Contains("role=\"alert\"", await response.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);
        Assert.Equal(ListingStatuses.Pending, (await ReloadAsync(listing.Id)).Status);
        Assert.Empty(await DecisionsAsync(host));
        Assert.DoesNotContain(Outbox.Sent, m => SentTo(m, host));
    }

    [Fact]
    public async Task Reject_WithAReasonAtTheCap_IsAccepted()
    {
        var (client, host, listing) = await ArrangeAsync();
        using var disposeClient = client;

        using var response = await RejectAsync(client, listing, new string('x', ListingModerationService.MaxReasonLength));

        Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
        Assert.Equal(ListingStatuses.Rejected, (await ReloadAsync(listing.Id)).Status);
        Assert.Single(await DecisionsAsync(host));
    }

    [Fact]
    public async Task AListingEditedAfterTheQueueWasLoaded_CannotBeApprovedOrRejected_WithTheOldToken()
    {
        var (client, host, listing) = await ArrangeAsync();
        using var disposeClient = client;
        using var queue = await client.GetAsync(PendingUrl, Ct);
        var oldToken = TokenFor(listing);
        Assert.Contains(oldToken, await queue.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);
        using (var scope = factory.Services.CreateScope())
        {
            var edit = new ListingInput(listing.CityId, true, false, false, 2, 3, "Changed after the review.", true);
            var result = await scope.ServiceProvider.GetRequiredService<ListingService>().UpdateAsync(host.Id, edit, Ct);
            Assert.True(result.Succeeded);
        }

        var outbox = Outbox.Sent.Count(m => SentTo(m, host));
        using var approve = await ApproveAsync(client, listing, oldToken);
        using var reject = await RejectAsync(client, listing, "Not suitable.", oldToken);

        foreach (var response in new[] { approve, reject })
        {
            Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
            Assert.Equal(PendingUrl + "?notice=changed", response.Headers.Location!.OriginalString);
        }

        Assert.Equal(ListingStatuses.Pending, (await ReloadAsync(listing.Id)).Status);
        Assert.Empty(await DecisionsAsync(host));
        Assert.Equal(outbox, Outbox.Sent.Count(m => SentTo(m, host)));
        using var notice = await client.GetAsync(PendingUrl + "?notice=changed", Ct);
        Assert.Contains("role=\"status\"", await notice.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);
    }

    [Theory]
    [InlineData("")]
    [InlineData("not-a-token")]
    public async Task ADecisionWithAMissingOrWrongToken_WritesNothing(string token)
    {
        var (client, host, listing) = await ArrangeAsync();
        using var disposeClient = client;

        using var approve = await ApproveAsync(client, listing, token);
        using var reject = await RejectAsync(client, listing, "Nope.", token);

        Assert.Equal(HttpStatusCode.Redirect, approve.StatusCode);
        Assert.Equal(HttpStatusCode.Redirect, reject.StatusCode);
        Assert.Equal(ListingStatuses.Pending, (await ReloadAsync(listing.Id)).Status);
        Assert.Empty(await DecisionsAsync(host));
    }

    [Fact]
    public async Task ADecisionOnAListingThatIsNoLongerPending_WritesNothing()
    {
        var (client, host, listing) = await ArrangeAsync(ListingStatuses.Approved);
        using var disposeClient = client;

        using var approve = await ApproveAsync(client, listing);
        using var reject = await RejectAsync(client, listing, "Too late.");

        Assert.Equal(HttpStatusCode.Redirect, approve.StatusCode);
        Assert.Equal(HttpStatusCode.Redirect, reject.StatusCode);
        Assert.Equal(PendingUrl + "?notice=already-decided", approve.Headers.Location!.OriginalString);
        Assert.Equal(ListingStatuses.Approved, (await ReloadAsync(listing.Id)).Status);
        Assert.Empty(await DecisionsAsync(host));
        Assert.DoesNotContain(Outbox.Sent, m => SentTo(m, host));
    }

    [Fact]
    public async Task TheStatusChangeAndTheDecision_AreOneTransaction()
    {
        var (client, host, listing) = await ArrangeAsync();
        using var disposeClient = client;
        await using (var db = factory.CreateDbContext())
        {
            await db.Database.ExecuteSqlRawAsync(
                "CREATE FUNCTION test_block_decision() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'blocked'; END $$", Ct);
            await db.Database.ExecuteSqlRawAsync(
                "CREATE TRIGGER test_block_decision BEFORE INSERT ON moderator_decision FOR EACH ROW EXECUTE FUNCTION test_block_decision()", Ct);
        }

        try
        {
            using var scope = factory.Services.CreateScope();
            var moderation = scope.ServiceProvider.GetRequiredService<ListingModerationService>();
            await Assert.ThrowsAnyAsync<DbUpdateException>(() => moderation.ApproveAsync(listing.Id, TokenFor(listing), Ct));
        }
        finally
        {
            await using var db = factory.CreateDbContext();
            await db.Database.ExecuteSqlRawAsync("DROP TRIGGER test_block_decision ON moderator_decision", Ct);
            await db.Database.ExecuteSqlRawAsync("DROP FUNCTION test_block_decision()", Ct);
        }

        Assert.Equal(ListingStatuses.Pending, (await ReloadAsync(listing.Id)).Status);
        Assert.Empty(await DecisionsAsync(host));
        Assert.DoesNotContain(Outbox.Sent, m => SentTo(m, host));
    }

    [Fact]
    public async Task GetOnApproveAndReject_RedirectsToThePendingQueue_AndChangesNothing()
    {
        var (client, host, listing) = await ArrangeAsync();
        using var disposeClient = client;

        foreach (var action in new[] { "approve", "reject" })
        {
            using var response = await client.GetAsync($"/es/mod/listings/{listing.Id}/{action}/", Ct);
            Assert.Equal(HttpStatusCode.Redirect, response.StatusCode);
            Assert.Equal(PendingUrl, response.Headers.Location!.OriginalString);
        }

        Assert.Equal(ListingStatuses.Pending, (await ReloadAsync(listing.Id)).Status);
        Assert.Empty(await DecisionsAsync(host));
    }

    [Fact]
    public async Task ConsentPage_ShowsKindsVersionsAndTimestamps_NeverTheEmail()
    {
        var (client, host, _) = await ArrangeAsync();
        using var disposeClient = client;
        var suffix = Convert.ToHexString(System.Security.Cryptography.RandomNumberGenerator.GetBytes(4)).ToLowerInvariant();
        var first = new LegalTextVersion { Document = "privacy_notice", Version = "v-a" + suffix, PublishedOn = new DateOnly(2027, 1, 1) };
        var second = new LegalTextVersion { Document = "terms", Version = "v-b" + suffix, PublishedOn = new DateOnly(2027, 1, 2) };
        await ListingTestSupport.InsertAsync(factory, first, second);
        await ListingTestSupport.InsertAsync(
            factory,
            new ConsentRecord { AccountId = host.Id, Kind = "age_18_plus", AcceptedAt = new DateTimeOffset(2027, 2, 3, 9, 30, 0, TimeSpan.Zero) },
            new ConsentRecord { AccountId = host.Id, Kind = "privacy_notice", LegalTextVersionId = first.Id, AcceptedAt = new DateTimeOffset(2027, 2, 3, 9, 31, 0, TimeSpan.Zero) },
            new ConsentRecord { AccountId = host.Id, Kind = "terms", LegalTextVersionId = second.Id, AcceptedAt = new DateTimeOffset(2027, 2, 3, 9, 32, 0, TimeSpan.Zero) });

        using var response = await client.GetAsync($"/es/mod/users/{host.Pseudonym.ToUpperInvariant()}/consents/", Ct);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var html = await response.Content.ReadAsStringAsync(Ct);
        Assert.Contains(host.Pseudonym, html, StringComparison.Ordinal);
        foreach (var expected in new[] { "age_18_plus", "privacy_notice", "terms", first.Version, second.Version, "2027-02-03 09:30", "2027-02-03 09:32" })
        {
            Assert.Contains(expected, html, StringComparison.Ordinal);
        }

        Assert.DoesNotContain(host.Email, html, StringComparison.Ordinal);
        Assert.True(html.IndexOf("age_18_plus", StringComparison.Ordinal) < html.IndexOf("terms</td>", StringComparison.Ordinal));
    }

    [Fact]
    public async Task ConsentPage_OfAnUnknownPseudonym_Is404()
    {
        var (client, _, _) = await ArrangeAsync();
        using var disposeClient = client;

        using var response = await client.GetAsync("/es/mod/users/" + Synthetic.Pseudonym() + "/consents/", Ct);

        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }

    [Fact]
    public async Task ConsentPage_RefusesANonModerator()
    {
        TestEnvironment.RequireDatabase();
        var host = await AuthTestSupport.AddAccountAsync(factory);
        using var client = factory.CreateFormClient();
        using var signIn = await AuthTestSupport.SignInAsync(factory, client, host);
        Assert.NotNull(AuthTestSupport.SessionCookie(signIn));

        using var response = await client.GetAsync($"/es/mod/users/{host.Pseudonym}/consents/", Ct);

        Assert.Equal(HttpStatusCode.Forbidden, response.StatusCode);
        Assert.Equal(string.Empty, await response.Content.ReadAsStringAsync(Ct));
    }
}
