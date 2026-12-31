using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Jobs.Rules;

public sealed class Rule07LogRetention : IRetentionRule
{
    public static readonly TimeSpan Limit = TimeSpan.FromDays(30);

    public int Number => 7;

    public string Name => "server/anti-abuse log";

    public async Task<RuleResult> ApplyAsync(AppDbContext db, DateTimeOffset now, CancellationToken ct)
    {
        var cutoff = now - Limit;
        var abuse = await db.Set<AbuseLogEntry>().Where(e => e.CreatedAt <= cutoff).ExecuteDeleteAsync(ct);
        var failures = await db.Set<EmailFailure>().Where(e => e.FailedAt <= cutoff).ExecuteDeleteAsync(ct);
        return new RuleResult(abuse + failures);
    }
}
