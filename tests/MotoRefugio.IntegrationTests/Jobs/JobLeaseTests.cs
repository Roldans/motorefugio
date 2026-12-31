using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Jobs;
using Xunit;

namespace MotoRefugio.IntegrationTests.Jobs;

public class JobLeaseTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private static readonly TimeSpan Ten = TimeSpan.FromMinutes(10);

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private static string UniqueJob() => "test_" + Guid.NewGuid().ToString("N")[..12];

    private async Task<bool> AcquireAsync(string job, TimeSpan duration)
    {
        using var scope = factory.Services.CreateScope();
        return await scope.ServiceProvider.GetRequiredService<JobLeaseService>().TryAcquireAsync(job, duration, Ct);
    }

    [Fact]
    public async Task TwoConcurrentAcquires_HaveExactlyOneWinner()
    {
        TestEnvironment.RequireDatabase();
        var job = UniqueJob();

        var results = await Task.WhenAll(
            Enumerable.Range(0, 4).Select(_ => Task.Run(() => AcquireAsync(job, Ten), Ct)));

        Assert.Single(results, r => r);
    }

    [Fact]
    public async Task HeldLease_MakesTheRunSkipAndDeleteNothing()
    {
        TestEnvironment.RequireDatabase();
        await RetentionTestSupport.DeleteLeaseAsync(factory, JobNames.Retention);
        var account = await AuthTestSupport.AddAccountAsync(factory);
        var session = await RetentionTestSupport.AddSessionAsync(factory, account, factory.Time.GetUtcNow() - TimeSpan.FromDays(1));
        Assert.True(await AcquireAsync(JobNames.Retention, Ten));

        var result = await RetentionTestSupport.RunAsync(factory);

        Assert.False(result.Acquired);
        Assert.True(await RetentionTestSupport.ExistsSessionAsync(factory, session));
        await RetentionTestSupport.DeleteLeaseAsync(factory, JobNames.Retention);
    }

    [Fact]
    public async Task ExpiredLease_CanBeAcquiredAgainButALiveOneCannot()
    {
        TestEnvironment.RequireDatabase();
        var job = UniqueJob();
        Assert.True(await AcquireAsync(job, Ten));

        factory.Time.Advance(TimeSpan.FromMinutes(9));
        Assert.False(await AcquireAsync(job, Ten));

        factory.Time.Advance(TimeSpan.FromMinutes(2));
        Assert.True(await AcquireAsync(job, Ten));
    }

    [Fact]
    public async Task Complete_RecordsTheTimeAndAllowsAnImmediateRerun()
    {
        TestEnvironment.RequireDatabase();
        var job = UniqueJob();
        Assert.True(await AcquireAsync(job, Ten));

        using (var scope = factory.Services.CreateScope())
        {
            await scope.ServiceProvider.GetRequiredService<JobLeaseService>().CompleteAsync(job, Ct);
        }

        var lease = await RetentionTestSupport.LeaseAsync(factory, job);
        Assert.Equal(factory.Time.GetUtcNow(), lease!.LastCompletedAt);
        Assert.True(await AcquireAsync(job, Ten));
    }

    [Fact]
    public async Task SuccessfulRun_SetsLastCompletedAtAndReleasesTheLease()
    {
        TestEnvironment.RequireDatabase();
        await RetentionTestSupport.DeleteLeaseAsync(factory, JobNames.Retention);

        var first = await RetentionTestSupport.RunAsync(factory);
        var second = await RetentionTestSupport.RunAsync(factory);

        Assert.True(first.Acquired);
        Assert.True(second.Acquired);
        var lease = await RetentionTestSupport.LeaseAsync(factory, JobNames.Retention);
        Assert.Equal(factory.Time.GetUtcNow(), lease!.LastCompletedAt);
    }

    [Fact]
    public async Task ThrowingRule_ReleasesTheLeaseWithoutCompletionAndOtherRulesStillRun()
    {
        TestEnvironment.RequireDatabase();
        await RetentionTestSupport.DeleteLeaseAsync(factory, JobNames.Retention);
        var secret = TestEnvironment.RuntimeSecret();
        var log = new CapturingLogger();
        var counting = new ScriptedRule(9, (_, _) => Task.FromResult(new RuleResult(3)));
        var throwing = new ScriptedRule(7, (_, _) => throw new InvalidOperationException(secret));

        var result = await RunWithAsync(log, throwing, counting);

        Assert.True(result.Acquired);
        Assert.True(result.Failed);
        Assert.Equal(3, result.Counts[9]);
        Assert.False(result.Counts.ContainsKey(7));
        var lease = await RetentionTestSupport.LeaseAsync(factory, JobNames.Retention);
        Assert.Null(lease!.LastCompletedAt);
        Assert.True(lease.LeasedUntil < factory.Time.GetUtcNow());
        Assert.Equal(nameof(InvalidOperationException), result.FailedRules[7]);
        var next = await RunWithAsync(new CapturingLogger(), counting);
        Assert.True(next.Acquired);
        Assert.Contains(log.Messages, m => m.Contains("rule 7", StringComparison.OrdinalIgnoreCase) || m.Contains("Rule 7", StringComparison.Ordinal));
        Assert.Contains(log.Messages, m => m.Contains(nameof(InvalidOperationException), StringComparison.Ordinal));
        Assert.DoesNotContain(log.Messages, m => m.Contains(secret, StringComparison.Ordinal));
        await RetentionTestSupport.DeleteLeaseAsync(factory, JobNames.Retention);
    }

    [Fact]
    public async Task AfterCommitRunsOnlyAfterTheCommitAndAFailedRuleRollsBack()
    {
        TestEnvironment.RequireDatabase();
        await RetentionTestSupport.DeleteLeaseAsync(factory, JobNames.Retention);
        var account = await AuthTestSupport.AddAccountAsync(factory);
        var past = factory.Time.GetUtcNow() - TimeSpan.FromDays(1);
        var committed = await RetentionTestSupport.AddSessionAsync(factory, account, past);
        var rolledBack = await RetentionTestSupport.AddSessionAsync(factory, account, past);
        var seenGoneAfterCommit = false;
        var good = new ScriptedRule(7, async (db, _) =>
        {
            await db.Set<Session>().Where(s => s.Key == committed).ExecuteDeleteAsync(Ct);
            var stillThereBeforeCommit = await RetentionTestSupport.ExistsSessionAsync(factory, committed);
            Assert.True(stillThereBeforeCommit);
            return new RuleResult(1, [async _ => seenGoneAfterCommit = !await RetentionTestSupport.ExistsSessionAsync(factory, committed)]);
        });
        var bad = new ScriptedRule(8, async (db, _) =>
        {
            await db.Set<Session>().Where(s => s.Key == rolledBack).ExecuteDeleteAsync(Ct);
            throw new InvalidOperationException();
        });

        var result = await RunWithAsync(new CapturingLogger(), good, bad);

        Assert.True(result.Failed);
        Assert.True(seenGoneAfterCommit);
        Assert.True(await RetentionTestSupport.ExistsSessionAsync(factory, rolledBack));
        await RetentionTestSupport.DeleteLeaseAsync(factory, JobNames.Retention);
    }

    private async Task<RetentionRunResult> RunWithAsync(CapturingLogger log, params IRetentionRule[] rules)
    {
        using var scope = factory.Services.CreateScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
        var job = new RetentionJob(db, scope.ServiceProvider.GetRequiredService<JobLeaseService>(), rules, factory.Time, log);
        return await job.RunOnceAsync(Ct);
    }

    private sealed class ScriptedRule(int number, Func<AppDbContext, DateTimeOffset, Task<RuleResult>> apply) : IRetentionRule
    {
        public int Number => number;

        public string Name => "scripted";

        public Task<RuleResult> ApplyAsync(AppDbContext db, DateTimeOffset now, CancellationToken ct) => apply(db, now);
    }

    private sealed class CapturingLogger : ILogger<RetentionJob>
    {
        private readonly List<string> _messages = [];

        public IReadOnlyList<string> Messages
        {
            get
            {
                lock (_messages)
                {
                    return [.. _messages];
                }
            }
        }

        public IDisposable? BeginScope<TState>(TState state)
            where TState : notnull => null;

        public bool IsEnabled(LogLevel logLevel) => true;

        public void Log<TState>(
            LogLevel logLevel, EventId eventId, TState state, Exception? exception, Func<TState, Exception?, string> formatter)
        {
            lock (_messages)
            {
                _messages.Add(formatter(state, exception) + (exception?.ToString() ?? string.Empty));
            }
        }
    }
}
