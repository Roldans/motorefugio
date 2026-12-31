using MotoRefugio.Web.Data;

namespace MotoRefugio.Web.Jobs;

public sealed record RuleResult(int Affected, IReadOnlyList<Func<CancellationToken, Task>> AfterCommit)
{
    public RuleResult(int affected)
        : this(affected, [])
    {
    }
}

/// <summary>One retention rule: "everything past its limit as of now" (data-model, Retention rules).</summary>
public interface IRetentionRule
{
    int Number { get; }

    string Name { get; }

    Task<RuleResult> ApplyAsync(AppDbContext db, DateTimeOffset now, CancellationToken ct);
}
