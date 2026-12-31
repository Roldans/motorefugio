using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Jobs.Rules;

public sealed class Rule09Sessions : IRetentionRule
{
    public int Number => 9;

    public string Name => "sessions";

    public async Task<RuleResult> ApplyAsync(AppDbContext db, DateTimeOffset now, CancellationToken ct)
    {
        var deleted = await db.Set<Session>().Where(s => s.ExpiresAt <= now).ExecuteDeleteAsync(ct);
        return new RuleResult(deleted);
    }
}
