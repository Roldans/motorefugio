using System.Text;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using MimeKit;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.IntegrationTests.Jobs;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Mail;
using Xunit;

namespace MotoRefugio.IntegrationTests.Mail;

// T041, FR-057: a failed email is retried 1, 5 and 30 minutes apart; a final failure leaves one row without content.
public class EmailRetryTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private InMemoryEmailSender Inner => factory.Services.GetRequiredService<InMemoryEmailSender>();

    private RetryingEmailSender Sender => (RetryingEmailSender)factory.Services.GetRequiredService<IEmailSender>();

    private static MimeMessage Message(string address, string subject)
    {
        var message = new MimeMessage();
        message.From.Add(MailboxAddress.Parse("no-reply@example.invalid"));
        message.To.Add(MailboxAddress.Parse(address));
        message.Subject = subject;
        message.Body = new TextPart("plain") { Text = "Body of " + subject };
        return message;
    }

    private async Task WaitForAttemptsAsync(int count)
    {
        for (var i = 0; i < 1000 && Inner.AttemptTimes.Count < count; i++)
        {
            await Task.Delay(10, Ct);
        }

        Assert.Equal(count, Inner.AttemptTimes.Count);
    }

    private async Task<List<EmailFailure>> FailuresAsync(string template)
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<EmailFailure>().AsNoTracking().Where(f => f.TemplateId == template).ToListAsync(Ct);
    }

    private async Task<string> RunFullFailureAsync(string template, long? accountId, string address, string subject)
    {
        Inner.Clear();
        Inner.FailAlways(new TimeoutException());
        await Sender.SendAsync(Message(address, subject), new EmailContext(template, accountId), Ct);
        foreach (var (minutes, attempt) in new[] { (1, 2), (5, 3), (30, 4) })
        {
            factory.Time.Advance(TimeSpan.FromMinutes(minutes));
            await WaitForAttemptsAsync(attempt);
        }

        await Sender.WhenIdleAsync();
        Inner.StopFailing();
        return template;
    }

    [Fact]
    public async Task AlwaysFailing_AttemptsAtZeroOneSixAndThirtySixMinutesAndSendsNothing()
    {
        TestEnvironment.RequireDatabase();
        var start = factory.Time.GetUtcNow();
        var template = "T_" + Guid.NewGuid().ToString("N")[..8];

        await RunFullFailureAsync(template, null, Synthetic.Email(), "subject");

        Assert.Equal([start, start.AddMinutes(1), start.AddMinutes(6), start.AddMinutes(36)], Inner.AttemptTimes);
        Assert.Empty(Inner.Sent);
    }

    [Fact]
    public async Task OneFailure_IsSentOnceAfterOneMinuteAndLeavesNoRow()
    {
        TestEnvironment.RequireDatabase();
        var template = "T_" + Guid.NewGuid().ToString("N")[..8];
        Inner.Clear();
        Inner.FailNext(1, new TimeoutException());

        await Sender.SendAsync(Message(Synthetic.Email(), "once"), new EmailContext(template, null), Ct);
        Assert.Empty(Inner.Sent);
        factory.Time.Advance(TimeSpan.FromMinutes(1));
        await Sender.WhenIdleAsync();

        Assert.Single(Inner.Sent);
        Assert.Empty(await FailuresAsync(template));
    }

    [Fact]
    public async Task LastFailure_RecordsOneRowWithoutTheAddressOrTheContent()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        var template = "T_" + Guid.NewGuid().ToString("N")[..8];
        var address = Synthetic.Email();
        var subject = "Subject-" + Guid.NewGuid().ToString("N");

        await RunFullFailureAsync(template, account.Id, address, subject);

        var row = Assert.Single(await FailuresAsync(template));
        Assert.Equal(4, row.Attempts);
        Assert.Equal(account.Id, row.RecipientAccountId);
        Assert.Equal("timeout", row.ErrorKind);
        Assert.Equal(factory.Time.GetUtcNow(), row.FailedAt);
        var everything = string.Join("|", row.TemplateId, row.ErrorKind, row.Attempts, row.RecipientAccountId, row.FailedAt);
        Assert.DoesNotContain(address, everything, StringComparison.OrdinalIgnoreCase);
        Assert.DoesNotContain(subject, everything, StringComparison.Ordinal);
        Assert.DoesNotContain("Body of", everything, StringComparison.Ordinal);
        Assert.True(Encoding.UTF8.GetByteCount(row.ErrorKind) <= 30);
    }

    [Fact]
    public async Task NoAccount_StoresANullRecipient()
    {
        TestEnvironment.RequireDatabase();
        var template = "T_" + Guid.NewGuid().ToString("N")[..8];

        await RunFullFailureAsync(template, null, Synthetic.Email(), "no account");

        Assert.Null(Assert.Single(await FailuresAsync(template)).RecipientAccountId);
    }

    [Fact]
    public async Task AnAccountDeletedBeforeTheLastFailure_StoresANullRecipient()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        await using (var db = factory.CreateDbContext())
        {
            await db.Set<Account>().Where(a => a.Id == account.Id).ExecuteDeleteAsync(Ct);
        }

        var template = "T_" + Guid.NewGuid().ToString("N")[..8];
        await RunFullFailureAsync(template, account.Id, Synthetic.Email(), "gone");

        Assert.Null(Assert.Single(await FailuresAsync(template)).RecipientAccountId);
    }

    [Fact]
    public async Task DeletingTheAccount_CascadesToItsFailures()
    {
        TestEnvironment.RequireDatabase();
        var account = await AuthTestSupport.AddAccountAsync(factory);
        var id = await RetentionTestSupport.AddEmailFailureAsync(factory, factory.Time.GetUtcNow(), account.Id);

        await using (var db = factory.CreateDbContext())
        {
            await db.Set<Account>().Where(a => a.Id == account.Id).ExecuteDeleteAsync(Ct);
        }

        Assert.False(await RetentionTestSupport.ExistsFailureAsync(factory, id));
    }

    [Fact]
    public async Task RecordedFailures_ArePurgedByTheRetentionJobAtExactlyThirtyDays()
    {
        TestEnvironment.RequireDatabase();
        var template = "T_" + Guid.NewGuid().ToString("N")[..8];
        await RunFullFailureAsync(template, null, Synthetic.Email(), "purge");
        var failedAt = (await FailuresAsync(template)).Single().FailedAt;

        factory.Time.SetUtcNow(failedAt + TimeSpan.FromDays(30) - TimeSpan.FromMinutes(1));
        await RetentionTestSupport.RunAsync(factory);
        Assert.Single(await FailuresAsync(template));

        factory.Time.SetUtcNow(failedAt + TimeSpan.FromDays(30));
        await RetentionTestSupport.RunAsync(factory);
        Assert.Empty(await FailuresAsync(template));
    }
}
