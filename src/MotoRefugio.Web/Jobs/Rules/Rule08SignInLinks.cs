using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Jobs.Rules;

public sealed class Rule08SignInLinks : IRetentionRule
{
    public static readonly TimeSpan Grace = TimeSpan.FromDays(1);

    public int Number => 8;

    public string Name => "sign-in links";

    public async Task<RuleResult> ApplyAsync(AppDbContext db, DateTimeOffset now, CancellationToken ct)
    {
        var cutoff = now - Grace;
        var deleted = await db.Set<SignInLink>()
            .Where(l => l.ExpiresAt <= cutoff || (l.UsedAt != null && l.UsedAt <= cutoff))
            .ExecuteDeleteAsync(ct);
        return new RuleResult(deleted);
    }
}
