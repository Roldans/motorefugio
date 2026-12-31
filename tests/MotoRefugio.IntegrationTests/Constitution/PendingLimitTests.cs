using System.Net;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Domain;
using MotoRefugio.Web.Mail;
using MotoRefugio.Web.Requests;
using Xunit;

namespace MotoRefugio.IntegrationTests.Constitution;

// C11 (FR-023): a traveller never has more than three pending requests, however fast they send them.
[Trait("Category", "Constitution")]
public class PendingLimitTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private DateOnly Today => factory.Time.TodayInMadrid();

    private async Task<(Account Traveller, Listing Listing)> ArrangeAsync()
    {
        TestEnvironment.RequireDatabase();
        var traveller = await RequestTestSupport.AddTravellerAsync(factory);
        var (_, listing) = await RequestTestSupport.AddApprovedListingAsync(factory);
        return (traveller, listing);
    }

    private async Task<RequestResult> SendAsync(long travellerId, long listingId, int offsetDays = 5)
    {
        using var scope = factory.Services.CreateScope();
        return await scope.ServiceProvider.GetRequiredService<RequestService>().SendAsync(
            travellerId, listingId, new RequestInput(Today.AddDays(offsetDays), Today.AddDays(offsetDays + 2), 1), "A synthetic request.", Ct);
    }

    private async Task<int> PendingAsync(long travellerId)
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<ContactRequest>().CountAsync(r => r.TravellerId == travellerId && r.State == ContactRequestStates.Pending, Ct);
    }

    [Fact]
    public async Task TheFourthPendingRequest_IsRefused_AndSavesNothing()
    {
        var (traveller, listing) = await ArrangeAsync();

        for (var i = 0; i < RequestService.MaxPending; i++)
        {
            Assert.Equal(RequestOutcome.Sent, (await SendAsync(traveller.Id, listing.Id, 5 + (i * 10))).Outcome);
        }

        var fourth = await SendAsync(traveller.Id, listing.Id, 60);

        Assert.Equal(RequestOutcome.PendingLimit, fourth.Outcome);
        Assert.Null(fourth.Request);
        Assert.Equal(3, await PendingAsync(traveller.Id));
        Assert.Equal(3, (await RequestTestSupport.RequestsOfAsync(factory, traveller.Id)).Count);
    }

    [Fact]
    public async Task TheFourthPendingRequest_BySignedInForm_IsRefusedWithAClearMessage_AndSendsNoEmail()
    {
        var (traveller, listing) = await ArrangeAsync();
        using var client = await RequestTestSupport.SignedInClientAsync(factory, traveller);
        for (var i = 0; i < 3; i++)
        {
            using var ok = await RequestTestSupport.PostRequestAsync(
                client, listing.Id, RequestTestSupport.Fields(Today.AddDays(5 + (i * 10)), Today.AddDays(7 + (i * 10))));
            Assert.Equal(HttpStatusCode.Redirect, ok.StatusCode);
        }

        var mails = factory.Services.GetRequiredService<InMemoryEmailSender>().Sent.Count;
        using var fourth = await RequestTestSupport.PostRequestAsync(
            client, listing.Id, RequestTestSupport.Fields(Today.AddDays(60), Today.AddDays(62)));

        Assert.Equal(HttpStatusCode.OK, fourth.StatusCode);
        Assert.Contains("Ya tienes 3 solicitudes", await fourth.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);
        Assert.Equal(3, await PendingAsync(traveller.Id));
        Assert.Equal(mails, factory.Services.GetRequiredService<InMemoryEmailSender>().Sent.Count);
    }

    [Fact]
    public async Task WithdrawingARequest_FreesASlot()
    {
        var (traveller, listing) = await ArrangeAsync();
        for (var i = 0; i < 3; i++)
        {
            Assert.Equal(RequestOutcome.Sent, (await SendAsync(traveller.Id, listing.Id, 5 + (i * 10))).Outcome);
        }

        Assert.Equal(RequestOutcome.PendingLimit, (await SendAsync(traveller.Id, listing.Id, 60)).Outcome);

        // The withdraw route is T075; the state change is what frees the slot, so the test makes it directly.
        await using (var db = factory.CreateDbContext())
        {
            var first = await db.Set<ContactRequest>().Where(r => r.TravellerId == traveller.Id).OrderBy(r => r.Id).FirstAsync(Ct);
            first.State = ContactRequestStates.Withdrawn;
            await db.SaveChangesAsync(Ct);
        }

        Assert.Equal(RequestOutcome.Sent, (await SendAsync(traveller.Id, listing.Id, 60)).Outcome);
        Assert.Equal(RequestOutcome.PendingLimit, (await SendAsync(traveller.Id, listing.Id, 70)).Outcome);
        Assert.Equal(3, await PendingAsync(traveller.Id));
    }

    [Theory]
    [InlineData(ContactRequestStates.Accepted)]
    [InlineData(ContactRequestStates.Declined)]
    [InlineData(ContactRequestStates.Expired)]
    [InlineData(ContactRequestStates.Withdrawn)]
    [InlineData(ContactRequestStates.Cancelled)]
    public async Task OnlyPendingRequestsCountTowardsTheLimit(string state)
    {
        var (traveller, listing) = await ArrangeAsync();
        for (var i = 0; i < 3; i++)
        {
            await ListingTestSupport.InsertAsync(factory, new ContactRequest
            {
                TravellerId = traveller.Id,
                HostId = listing.HostId,
                ListingId = listing.Id,
                ArrivalOn = Today.AddDays(5 + i),
                DepartureOn = Today.AddDays(7 + i),
                People = 1,
                Message = "A synthetic request.",
                State = state,
                SentAt = factory.Time.GetUtcNow(),
            });
        }

        Assert.Equal(RequestOutcome.Sent, (await SendAsync(traveller.Id, listing.Id)).Outcome);
    }

    [Fact]
    public async Task TheLimit_IsPerTraveller()
    {
        var (traveller, listing) = await ArrangeAsync();
        var other = await RequestTestSupport.AddTravellerAsync(factory);
        for (var i = 0; i < 3; i++)
        {
            Assert.Equal(RequestOutcome.Sent, (await SendAsync(traveller.Id, listing.Id, 5 + (i * 10))).Outcome);
        }

        Assert.Equal(RequestOutcome.Sent, (await SendAsync(other.Id, listing.Id)).Outcome);
    }

    [Fact]
    public async Task TwoParallelPosts_WithTwoPendingAlready_LetExactlyOneThrough_EveryTime()
    {
        var (traveller, listing) = await ArrangeAsync();
        Assert.Equal(RequestOutcome.Sent, (await SendAsync(traveller.Id, listing.Id, 5)).Outcome);
        Assert.Equal(RequestOutcome.Sent, (await SendAsync(traveller.Id, listing.Id, 15)).Outcome);

        for (var round = 0; round < 5; round++)
        {
            // Each round starts again from two pending: free every request beyond the first two.
            await using (var db = factory.CreateDbContext())
            {
                var extra = await db.Set<ContactRequest>().Where(r => r.TravellerId == traveller.Id)
                    .OrderBy(r => r.Id).Skip(2).ToListAsync(Ct);
                extra.ForEach(r => r.State = ContactRequestStates.Withdrawn);
                await db.SaveChangesAsync(Ct);
            }

            Assert.Equal(2, await PendingAsync(traveller.Id));
            var gate = new TaskCompletionSource();
            var attempts = Enumerable.Range(0, 2).Select(i => Task.Run(async () =>
            {
                await gate.Task;
                return await SendAsync(traveller.Id, listing.Id, 30 + (i * 10));
            }, Ct)).ToList();
            gate.SetResult();
            var results = await Task.WhenAll(attempts);

            Assert.Equal(1, results.Count(r => r.Outcome == RequestOutcome.Sent));
            Assert.Equal(1, results.Count(r => r.Outcome == RequestOutcome.PendingLimit));
            Assert.Equal(3, await PendingAsync(traveller.Id));
        }
    }

    [Fact]
    public async Task ManyParallelPosts_FromNone_LetExactlyThreeThrough()
    {
        var (traveller, listing) = await ArrangeAsync();
        var gate = new TaskCompletionSource();
        var attempts = Enumerable.Range(0, 6).Select(i => Task.Run(async () =>
        {
            await gate.Task;
            return await SendAsync(traveller.Id, listing.Id, 5 + (i * 3));
        }, Ct)).ToList();
        gate.SetResult();

        var results = await Task.WhenAll(attempts);

        Assert.Equal(3, results.Count(r => r.Outcome == RequestOutcome.Sent));
        Assert.Equal(3, results.Count(r => r.Outcome == RequestOutcome.PendingLimit));
        Assert.Equal(3, await PendingAsync(traveller.Id));
    }

    [Fact]
    public async Task TwoParallelPostsOverHttp_WithTwoPendingAlready_LetExactlyOneThrough()
    {
        var (traveller, listing) = await ArrangeAsync();
        Assert.Equal(RequestOutcome.Sent, (await SendAsync(traveller.Id, listing.Id, 5)).Outcome);
        Assert.Equal(RequestOutcome.Sent, (await SendAsync(traveller.Id, listing.Id, 15)).Outcome);
        using var first = await RequestTestSupport.SignedInClientAsync(factory, traveller);
        using var second = await RequestTestSupport.SignedInClientAsync(factory, traveller);
        var tokenFirst = await first.GetTokenAsync(RequestTestSupport.TokenPage, Ct);
        var tokenSecond = await second.GetTokenAsync(RequestTestSupport.TokenPage, Ct);
        var gate = new TaskCompletionSource();

        Task<HttpStatusCode> Post(FormClient client, string token, int offset) => Task.Run(async () =>
        {
            var fields = RequestTestSupport.Fields(Today.AddDays(offset), Today.AddDays(offset + 2));
            fields.Add(new(FormClient.TokenField, token));
            await gate.Task;
            using var response = await client.PostFormWithoutTokenAsync(RequestTestSupport.FormUrl(listing.Id), fields, Ct);
            return response.StatusCode;
        }, Ct);

        var posts = new[] { Post(first, tokenFirst, 30), Post(second, tokenSecond, 40) };
        gate.SetResult();
        var statuses = await Task.WhenAll(posts);

        Assert.Equal(1, statuses.Count(s => s == HttpStatusCode.Redirect));
        Assert.Equal(1, statuses.Count(s => s == HttpStatusCode.OK));
        Assert.Equal(3, await PendingAsync(traveller.Id));
    }
}
