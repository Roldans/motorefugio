using System.Net;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Data.Entities;
using Xunit;

namespace MotoRefugio.IntegrationTests.Moderation;

// The switch is one global row, so every class that reads or writes it shares this collection and runs serially.
[Collection("SiteSetting")]
public class TravellerSwitchTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private const string Url = "/en/mod/switch/";

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private async Task<FormClient> ModeratorClientAsync(bool open)
    {
        TestEnvironment.RequireDatabase();
        await SetRowAsync(open);
        var moderator = await AuthTestSupport.AddAccountAsync(factory, b => b.AsModerator());
        var client = factory.CreateFormClient();
        using var signIn = await AuthTestSupport.SignInAsync(factory, client, moderator);
        Assert.NotNull(AuthTestSupport.SessionCookie(signIn));
        return client;
    }

    private async Task SetRowAsync(bool open)
    {
        await using var db = factory.CreateDbContext();
        await db.Set<SiteSetting>().Where(s => s.Id == SiteSetting.SingleRowId)
            .ExecuteUpdateAsync(u => u.SetProperty(s => s.TravellerRegistrationOpen, open), Ct);
    }

    private async Task<bool> RowAsync()
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<SiteSetting>().AsNoTracking().Where(s => s.Id == SiteSetting.SingleRowId)
            .Select(s => s.TravellerRegistrationOpen).SingleAsync(Ct);
    }

    private async Task<List<ModeratorDecision>> SwitchDecisionsAsync()
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<ModeratorDecision>().AsNoTracking()
            .Where(d => d.Action == ModeratorActions.SwitchOpen || d.Action == ModeratorActions.SwitchClose)
            .OrderBy(d => d.Id).ToListAsync(Ct);
    }

    private Task<HttpResponseMessage> PostAsync(FormClient client, bool open)
        => client.PostFormAsync(Url, [new("open", open ? "true" : "false")], null, Ct);

    [Fact]
    public async Task Get_ShowsTheStateAndTheApprovedHostCountAgainstTwenty()
    {
        using var client = await ModeratorClientAsync(open: false);
        var before = await ApprovedCountAsync();
        using var closed = await client.GetAsync(Url, Ct);
        var after = await ApprovedCountAsync();
        Assert.Equal(HttpStatusCode.OK, closed.StatusCode);
        Assert.Contains("no-store", closed.Headers.CacheControl?.ToString(), StringComparison.Ordinal);
        var html = await closed.Content.ReadAsStringAsync(Ct);
        Assert.Contains("Traveller sign-ups are closed.", html, StringComparison.Ordinal);
        Assert.InRange(ShownCount(html), before, after);

        await SetRowAsync(true);
        using var open = await client.GetAsync(Url, Ct);
        Assert.Contains("Traveller sign-ups are open.", await open.Content.ReadAsStringAsync(Ct), StringComparison.Ordinal);
    }

    [Fact]
    public async Task Get_CountsOnlyApprovedListings()
    {
        using var client = await ModeratorClientAsync(open: false);
        var city = await ListingTestSupport.AddCityAsync(factory);
        var host = await AuthTestSupport.AddAccountAsync(factory);
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(host.Id, city.Id, l => l.Status = ListingStatuses.Approved));
        var other = await AuthTestSupport.AddAccountAsync(factory);
        await ListingTestSupport.InsertAsync(factory, ListingTestSupport.NewListing(other.Id, city.Id, l => l.Status = ListingStatuses.Pending));

        var before = await ApprovedCountAsync();
        using var response = await client.GetAsync(Url, Ct);
        var after = await ApprovedCountAsync();
        Assert.InRange(ShownCount(await response.Content.ReadAsStringAsync(Ct)), before, after);
    }

    private async Task<int> ApprovedCountAsync()
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<Listing>().CountAsync(l => l.Status == ListingStatuses.Approved, Ct);
    }

    private static int ShownCount(string html)
    {
        var match = System.Text.RegularExpressions.Regex.Match(html, @"(\d+) of 20 approved hosts\.");
        Assert.True(match.Success, "The page must show the approved-host count against 20.");
        return int.Parse(match.Groups[1].Value, System.Globalization.CultureInfo.InvariantCulture);
    }

    [Fact]
    public async Task PostOpen_OpensTheSwitch_AndWritesTheDecision()
    {
        using var client = await ModeratorClientAsync(open: false);
        var before = (await SwitchDecisionsAsync()).Count;

        using var post = await PostAsync(client, true);

        Assert.Equal(HttpStatusCode.Redirect, post.StatusCode);
        Assert.Equal(Url, post.Headers.Location?.OriginalString);
        Assert.True(await RowAsync());
        var decisions = await SwitchDecisionsAsync();
        Assert.Equal(before + 1, decisions.Count);
        var last = decisions[^1];
        Assert.Equal(ModeratorActions.SwitchOpen, last.Action);
        Assert.Null(last.Reason);
        Assert.Null(last.SubjectPublicId);
        Assert.InRange(last.DecidedAt, factory.Time.GetUtcNow().AddMinutes(-5), factory.Time.GetUtcNow().AddMinutes(5));
    }

    [Fact]
    public async Task PostClose_ClosesTheSwitch_AndWritesTheDecision()
    {
        using var client = await ModeratorClientAsync(open: true);
        var before = (await SwitchDecisionsAsync()).Count;

        using var post = await PostAsync(client, false);

        Assert.Equal(HttpStatusCode.Redirect, post.StatusCode);
        Assert.False(await RowAsync());
        var decisions = await SwitchDecisionsAsync();
        Assert.Equal(before + 1, decisions.Count);
        Assert.Equal(ModeratorActions.SwitchClose, decisions[^1].Action);
    }

    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task PostingTheCurrentState_ChangesNothing_AndWritesNoDecision(bool state)
    {
        using var client = await ModeratorClientAsync(open: state);
        var before = (await SwitchDecisionsAsync()).Count;

        using var post = await PostAsync(client, state);

        Assert.Equal(HttpStatusCode.Redirect, post.StatusCode);
        Assert.Equal(state, await RowAsync());
        Assert.Equal(before, (await SwitchDecisionsAsync()).Count);
    }

    [Fact]
    public async Task Post_WithoutAntiforgeryToken_IsRejected()
    {
        using var client = await ModeratorClientAsync(open: false);
        var before = (await SwitchDecisionsAsync()).Count;

        using var post = await client.PostFormWithoutTokenAsync(Url, [new("open", "true")], Ct);

        Assert.Equal(HttpStatusCode.BadRequest, post.StatusCode);
        Assert.False(await RowAsync());
        Assert.Equal(before, (await SwitchDecisionsAsync()).Count);
    }

    [Fact]
    public async Task NonModerator_IsForbidden_OnGetAndPost()
    {
        TestEnvironment.RequireDatabase();
        await SetRowAsync(false);
        var account = await AuthTestSupport.AddAccountAsync(factory);
        using var client = factory.CreateFormClient();
        using var signIn = await AuthTestSupport.SignInAsync(factory, client, account);
        Assert.NotNull(AuthTestSupport.SessionCookie(signIn));

        using var get = await client.GetAsync(Url, Ct);
        using var post = await client.PostRawAsync(Url, new FormUrlEncodedContent([new("open", "true")]), Ct);

        Assert.Equal(HttpStatusCode.Forbidden, get.StatusCode);
        Assert.Equal(HttpStatusCode.Forbidden, post.StatusCode);
        Assert.False(await RowAsync());
    }
}
