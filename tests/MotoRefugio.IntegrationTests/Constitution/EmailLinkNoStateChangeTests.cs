using System.Net;
using System.Text.RegularExpressions;
using Microsoft.AspNetCore.DataProtection;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata;
using Microsoft.Extensions.DependencyInjection;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Domain;
using MotoRefugio.Web.Listings;
using MotoRefugio.Web.Mail;
using MotoRefugio.Web.Requests;
using Xunit;

namespace MotoRefugio.IntegrationTests.Constitution;

// One change a link may cause. A cell change on the accounts table must be on the recipient's own row.
public sealed record AllowedChange(Type Entity, string? Property, bool RowAdded = false)
{
    public static AllowedChange Added<T>() => new(typeof(T), null, true);

    public static AllowedChange Cell<T>(string property) => new(typeof(T), property);
}

// An email link type for the C9 harness: how to build one for an account, and the only changes opening it may cause.
// Later stories add their entries to EmailLinkTypes.All (T061, T102, T117); T080 added the request emails.
public sealed record EmailLinkType(
    string Name, Func<AppFactory, Account, Task<string>> BuildUrl, IReadOnlyList<AllowedChange> Allowed);

public static partial class EmailLinkTypes
{
    private static readonly AllowedChange[] SignInChanges =
    [
        AllowedChange.Added<Session>(),
        AllowedChange.Cell<SignInLink>(nameof(SignInLink.UsedAt)),
        AllowedChange.Cell<Account>(nameof(Account.LastActivityOn)),
        AllowedChange.Cell<Account>(nameof(Account.InactivityWarnedOn)),
    ];

    public static IReadOnlyList<EmailLinkType> All { get; } =
    [
        new("magic", (f, a) => Link(f, a, SignInKinds.Magic), SignInChanges),
        new("email_link", (f, a) => Link(f, a, SignInKinds.EmailLink), SignInChanges),
        new("e04_listing_approved", (f, a) => ListingMailLink(f, a, (emails, account, ct) => emails.SendApprovedAsync(account, ct)), SignInChanges),
        new("e05_listing_rejected", (f, a) => ListingMailLink(f, a, (emails, account, ct) => emails.SendRejectedAsync(account, "Needs more detail.", ct)), SignInChanges),
        new("e06_request_new", (f, a) => RequestMailLink(f, a, RequestEmails.NewTemplate), SignInChanges),
        new("e07_request_accepted", (f, a) => RequestMailLink(f, a, RequestEmails.AcceptedTemplate), SignInChanges),
        new("e08_request_declined", (f, a) => RequestMailLink(f, a, RequestEmails.DeclinedTemplate), SignInChanges),
        new("e09_request_expired", (f, a) => RequestMailLink(f, a, RequestEmails.ExpiredTemplate), SignInChanges),
        new("e11_stay_cancelled", (f, a) => RequestMailLink(f, a, RequestEmails.StayCancelledTemplate), SignInChanges),
        new("unsubscribe", Unsubscribe, [AllowedChange.Cell<Account>(nameof(Account.NotificationsOptOut))]),
    ];

    public static TheoryData<string> Names => [.. All.Select(t => t.Name)];

    public static EmailLinkType Get(string name) => All.Single(t => t.Name == name);

    private static async Task<string> Link(AppFactory factory, Account account, string kind)
        => "/s/" + await AuthTestSupport.CreateLinkAsync(factory, account, kind);

    // Sends the real email and returns the path of the sign-in link it carries.
    private static async Task<string> ListingMailLink(
        AppFactory factory, Account account, Func<ListingEmails, Account, CancellationToken, Task> send)
    {
        var outbox = factory.Services.GetRequiredService<InMemoryEmailSender>();
        var already = outbox.Sent.Count;
        using (var scope = factory.Services.CreateScope())
        {
            await send(scope.ServiceProvider.GetRequiredService<ListingEmails>(), account, TestContext.Current.CancellationToken);
        }

        var message = outbox.Sent.Skip(already).Single(m => m.To.Mailboxes.Any(b => b.Address == account.Email));
        var match = SignInPath().Match(message.HtmlBody ?? string.Empty);
        Assert.True(match.Success, "The email carries no sign-in link.");
        return match.Value;
    }

    // Sends the real request email to the account and returns the path of the sign-in link it carries.
    private static async Task<string> RequestMailLink(AppFactory factory, Account account, string template)
    {
        var outbox = factory.Services.GetRequiredService<InMemoryEmailSender>();
        var already = outbox.Sent.Count;
        var other = await AuthTestSupport.AddAccountAsync(factory);
        var arrival = factory.Time.TodayInMadrid().AddDays(10);
        var request = new ContactRequest
        {
            Id = 1,
            HostId = template == RequestEmails.NewTemplate ? account.Id : other.Id,
            TravellerId = template == RequestEmails.NewTemplate ? other.Id : account.Id,
            ArrivalOn = arrival,
            DepartureOn = arrival.AddDays(2),
            People = 1,
            Message = "A synthetic request.",
        };
        using (var scope = factory.Services.CreateScope())
        {
            var emails = scope.ServiceProvider.GetRequiredService<RequestEmails>();
            var ct = TestContext.Current.CancellationToken;
            await (template switch
            {
                RequestEmails.NewTemplate => emails.SendNewAsync(request, ct),
                RequestEmails.AcceptedTemplate => emails.SendAcceptedAsync(request, ct),
                RequestEmails.DeclinedTemplate => emails.SendDeclinedAsync(request, ct),
                RequestEmails.ExpiredTemplate => emails.SendExpiredAsync(request, ct),
                _ => emails.SendStayCancelledAsync(account.Id, arrival, arrival.AddDays(2), ct),
            });
        }

        var message = outbox.Sent.Skip(already).Single(m => m.To.Mailboxes.Any(b => b.Address == account.Email));
        var match = SignInPath().Match(message.HtmlBody ?? string.Empty);
        Assert.True(match.Success, "The email carries no sign-in link.");
        return match.Value;
    }

    [GeneratedRegex("/s/[A-Za-z0-9_-]+", RegexOptions.CultureInvariant, matchTimeoutMilliseconds: 2000)]
    private static partial Regex SignInPath();

    private static Task<string> Unsubscribe(AppFactory factory, Account account)
        => Task.FromResult("/u/" + factory.Services.GetRequiredService<UnsubscribeTokens>().Protect(account.PublicId));
}

// Compares two table snapshots with the changes a link may cause; everything else is a violation.
public static class EmailLinkDiffRules
{
    public static List<string> Violations(SnapshotDiff diff, IReadOnlyList<AllowedChange> allowed, long recipientId, IModel model)
    {
        var accountTable = TableOf<Account>(model);
        var recipientRow = "id=" + recipientId.ToString(System.Globalization.CultureInfo.InvariantCulture);
        var problems = new List<string>();
        foreach (var table in diff.Tables)
        {
            problems.AddRange(table.Removed.Select(r => $"{table.Table}: row removed ({r})"));
            foreach (var row in table.Added)
            {
                if (!allowed.Any(a => a.RowAdded && TableOf(model, a.Entity) == table.Table))
                {
                    problems.Add($"{table.Table}: row added ({row})");
                }
            }

            foreach (var cell in table.Changed)
            {
                var permitted = allowed.Any(a =>
                    !a.RowAdded
                    && TableOf(model, a.Entity) == table.Table
                    && ColumnOf(model, a.Entity, a.Property!) == cell.Column
                    && (table.Table != accountTable || cell.Row == recipientRow));
                if (!permitted)
                {
                    problems.Add($"{table.Table}: {cell.Row} column {cell.Column} changed ({cell.Old} -> {cell.New})");
                }
            }
        }

        return problems;
    }

    public static string TableOf<T>(IModel model) => TableOf(model, typeof(T));

    public static string TableOf(IModel model, Type entity)
    {
        var type = model.FindEntityType(entity) ?? throw new InvalidOperationException($"{entity.Name} is not in the model.");
        var table = type.GetTableName() ?? throw new InvalidOperationException($"{entity.Name} has no table.");
        var schema = type.GetSchema();
        return schema is null or "public" ? table : schema + "." + table;
    }

    public static string ColumnOf(IModel model, Type entity, string property)
        => (model.FindEntityType(entity) ?? throw new InvalidOperationException($"{entity.Name} is not in the model."))
            .FindProperty(property)?.GetColumnName()
            ?? throw new InvalidOperationException($"{entity.Name}.{property} is not in the model.");
}

// Opening an email link without a session changes only what the link is for (FR-055, C9).
[Trait("Category", "Constitution")]
public class EmailLinkNoStateChangeTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private async Task<(Account Recipient, Account Bystander)> AccountsAsync()
    {
        TestEnvironment.RequireDatabase();
        var recipient = await AuthTestSupport.AddAccountAsync(factory);
        var bystander = await AuthTestSupport.AddAccountAsync(factory, b => b.AsModerator());
        await using var db = factory.CreateDbContext();
        var stale = factory.Time.TodayInMadrid().AddDays(-40);
        await db.Set<Account>().Where(a => a.Id == recipient.Id || a.Id == bystander.Id).ExecuteUpdateAsync(
            set => set.SetProperty(a => a.LastActivityOn, stale).SetProperty(a => a.InactivityWarnedOn, stale.AddDays(10)), Ct);
        return (recipient, bystander);
    }

    // The first use of Data Protection writes its key to the database; do it before the "before" snapshot.
    private void WarmUpDataProtection()
        => factory.Services.GetRequiredService<IDataProtectionProvider>().CreateProtector("warm-up").Protect("x");

    private Task<TableSnapshot> SnapshotAsync()
        => TableSnapshot.CaptureAsync(factory.Database.ConnectionString, factory.CreateDbContext().Model, Ct);

    public static TheoryData<string> LinkTypes => EmailLinkTypes.Names;

    [Theory]
    [MemberData(nameof(LinkTypes))]
    public async Task OpeningALink_WithoutASession_ChangesOnlyWhatItIsFor(string name)
    {
        var type = EmailLinkTypes.Get(name);
        var (recipient, _) = await AccountsAsync();
        var path = await type.BuildUrl(factory, recipient);
        WarmUpDataProtection();
        var before = await SnapshotAsync();
        using var client = factory.CreateFormClient();

        using var response = await client.GetAsync(path, Ct);

        Assert.True(response.StatusCode is HttpStatusCode.OK or HttpStatusCode.Redirect, $"{name}: status {(int)response.StatusCode}.");
        var diff = before.Diff(await SnapshotAsync());
        var model = factory.CreateDbContext().Model;
        Assert.False(diff.IsEmpty, $"{name}: opening the link changed nothing, so the check proves nothing.");
        var problems = EmailLinkDiffRules.Violations(diff, type.Allowed, recipient.Id, model);
        Assert.True(problems.Count == 0, $"{name}: " + string.Join("; ", problems) + Environment.NewLine + diff);
        await AssertSessionsBelongToTheRecipientAsync(diff, model, recipient.Id);
    }

    private async Task AssertSessionsBelongToTheRecipientAsync(SnapshotDiff diff, IModel model, long recipientId)
    {
        var added = diff.For(EmailLinkDiffRules.TableOf<Session>(model))?.Added ?? [];
        var rows = await AuthTestSupport.SessionsAsync(factory);
        foreach (var key in added)
        {
            var row = Assert.Single(rows, r => "key=" + r.Key == key);
            Assert.Equal(recipientId, row.AccountId);
        }
    }

    [Fact]
    public void TheRegistry_ListsMagicEmailLinkListingMailsRequestMailsAndUnsubscribe()
    {
        var names = EmailLinkTypes.All.Select(t => t.Name).ToList();

        Assert.Contains("magic", names);
        Assert.Contains("email_link", names);
        Assert.Contains("unsubscribe", names);
        Assert.Contains("e04_listing_approved", names);
        Assert.Contains("e05_listing_rejected", names);
        foreach (var request in new[] { "e06_request_new", "e07_request_accepted", "e08_request_declined", "e09_request_expired", "e11_stay_cancelled" })
        {
            Assert.Contains(request, names);
        }

        Assert.Equal(names.Count, names.Distinct(StringComparer.Ordinal).Count());
    }

    [Fact]
    public async Task TheAssertion_FailsOnAStrayChange_OfAnotherAccount_OfAnotherColumn_OrOfARemovedRow()
    {
        var (recipient, bystander) = await AccountsAsync();
        var model = factory.CreateDbContext().Model;
        var allowed = EmailLinkTypes.Get("unsubscribe").Allowed;
        var before = await SnapshotAsync();
        var clean = EmailLinkDiffRules.Violations(before.Diff(await SnapshotAsync()), allowed, recipient.Id, model);
        Assert.Empty(clean);

        await using (var db = factory.CreateDbContext())
        {
            await db.Set<Account>().Where(a => a.Id == recipient.Id)
                .ExecuteUpdateAsync(set => set.SetProperty(a => a.NotificationsOptOut, true), Ct);
        }

        Assert.Empty(EmailLinkDiffRules.Violations(before.Diff(await SnapshotAsync()), allowed, recipient.Id, model));

        await using (var db = factory.CreateDbContext())
        {
            await db.Set<Account>().Where(a => a.Id == bystander.Id)
                .ExecuteUpdateAsync(set => set.SetProperty(a => a.NotificationsOptOut, true), Ct);
        }

        Assert.NotEmpty(EmailLinkDiffRules.Violations(before.Diff(await SnapshotAsync()), allowed, recipient.Id, model));

        var beforeColumn = await SnapshotAsync();
        await using (var db = factory.CreateDbContext())
        {
            await db.Set<Account>().Where(a => a.Id == recipient.Id)
                .ExecuteUpdateAsync(set => set.SetProperty(a => a.Pseudonym, Synthetic.Pseudonym()), Ct);
        }

        Assert.NotEmpty(EmailLinkDiffRules.Violations(beforeColumn.Diff(await SnapshotAsync()), allowed, recipient.Id, model));

        var beforeRemoval = await SnapshotAsync();
        await using (var db = factory.CreateDbContext())
        {
            await db.Set<Account>().Where(a => a.Id == bystander.Id).ExecuteDeleteAsync(Ct);
        }

        Assert.NotEmpty(EmailLinkDiffRules.Violations(beforeRemoval.Diff(await SnapshotAsync()), allowed, recipient.Id, model));
    }
}
