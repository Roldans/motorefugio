using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;

namespace MotoRefugio.Web.Jobs;

/// <summary>Single-runner lease per job, so two hosts (or the CLI and the host) never run the same job at once.</summary>
public sealed class JobLeaseService(AppDbContext db, TimeProvider time)
{
    public static readonly TimeSpan DefaultDuration = TimeSpan.FromMinutes(10);

    /// <summary>One atomic statement: true when this caller now holds the lease.</summary>
    public async Task<bool> TryAcquireAsync(string job, TimeSpan duration, CancellationToken ct)
    {
        var now = time.GetUtcNow();
        var until = now + duration;
        var rows = await db.Database.ExecuteSqlInterpolatedAsync(
            $"""
            INSERT INTO job_lease (job_name, leased_until) VALUES ({job}, {until})
            ON CONFLICT (job_name) DO UPDATE SET leased_until = EXCLUDED.leased_until
            WHERE job_lease.leased_until < {now}
            """,
            ct);
        return rows == 1;
    }

    /// <summary>Releases the lease without recording a completion.</summary>
    public async Task ReleaseAsync(string job, CancellationToken ct)
    {
        var release = DateTimeOffset.UnixEpoch;
        await db.Database.ExecuteSqlInterpolatedAsync(
            $"UPDATE job_lease SET leased_until = {release} WHERE job_name = {job}",
            ct);
    }

    /// <summary>Records the completion and releases the lease.</summary>
    public async Task CompleteAsync(string job, CancellationToken ct)
    {
        var now = time.GetUtcNow();
        var release = DateTimeOffset.UnixEpoch;
        await db.Database.ExecuteSqlInterpolatedAsync(
            $"UPDATE job_lease SET last_completed_at = {now}, leased_until = {release} WHERE job_name = {job}",
            ct);
    }
}
