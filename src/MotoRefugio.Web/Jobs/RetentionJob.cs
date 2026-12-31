using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;

namespace MotoRefugio.Web.Jobs;

public sealed record RetentionRunResult(bool Acquired, IReadOnlyDictionary<int, int> Counts, bool Failed)
{
    /// <summary>Rule number to exception type name; never exception messages.</summary>
    public IReadOnlyDictionary<int, string> FailedRules { get; init; } = new Dictionary<int, string>();
}

public interface IRetentionJob
{
    Task<RetentionRunResult> RunOnceAsync(CancellationToken ct);
}

public sealed partial class RetentionJob(
    AppDbContext db,
    JobLeaseService leases,
    IEnumerable<IRetentionRule> rules,
    TimeProvider time,
    ILogger<RetentionJob> logger) : IRetentionJob
{
    public async Task<RetentionRunResult> RunOnceAsync(CancellationToken ct)
    {
        if (!await leases.TryAcquireAsync(JobNames.Retention, JobLeaseService.DefaultDuration, ct))
        {
            LogSkipped(logger);
            return new RetentionRunResult(false, new Dictionary<int, int>(), false);
        }

        var counts = new Dictionary<int, int>();
        var failedRules = new Dictionary<int, string>();
        try
        {
            foreach (var rule in rules.OrderBy(r => r.Number))
            {
                try
                {
                    counts[rule.Number] = await RunRuleAsync(rule, ct);
                }
                catch (OperationCanceledException) when (ct.IsCancellationRequested)
                {
                    throw;
                }
                catch (Exception ex)
                {
                    failedRules[rule.Number] = ex.GetType().Name;
                    LogRuleFailed(logger, rule.Number, ex.GetType().Name);
                }
            }

            var failed = failedRules.Count > 0;
            if (!failed)
            {
                await leases.CompleteAsync(JobNames.Retention, ct);
            }

            LogDone(logger, string.Join(", ", counts.Select(c => $"rule{c.Key}={c.Value}")), failed);
            return new RetentionRunResult(true, counts, failed) { FailedRules = failedRules };
        }
        finally
        {
            await leases.ReleaseAsync(JobNames.Retention, CancellationToken.None);
        }
    }

    private async Task<int> RunRuleAsync(IRetentionRule rule, CancellationToken ct)
    {
        RuleResult result;
        await using (var transaction = await db.Database.BeginTransactionAsync(ct))
        {
            result = await rule.ApplyAsync(db, time.GetUtcNow(), ct);
            await transaction.CommitAsync(ct);
        }

        foreach (var action in result.AfterCommit)
        {
            await action(ct);
        }

        return result.Affected;
    }

    [LoggerMessage(Level = LogLevel.Information, Message = "Retention run skipped, lease held")]
    private static partial void LogSkipped(ILogger logger);

    [LoggerMessage(Level = LogLevel.Error, Message = "Retention rule {Rule} failed: {ErrorType}")]
    private static partial void LogRuleFailed(ILogger logger, int rule, string errorType);

    [LoggerMessage(Level = LogLevel.Information, Message = "Retention run done: {Counts}; failed={Failed}")]
    private static partial void LogDone(ILogger logger, string counts, bool failed);
}
