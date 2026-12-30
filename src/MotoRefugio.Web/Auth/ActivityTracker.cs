using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Domain;

namespace MotoRefugio.Web.Auth;

public sealed class ActivityTracker(AppDbContext db, TimeProvider time)
{
    /// <summary>
    /// Sets LastActivityOn to today (Madrid) and clears InactivityWarnedOn. Writes only when something
    /// changes; returns true only when a row was written.
    /// </summary>
    public async Task<bool> RecordAsync(long accountId, CancellationToken ct = default)
    {
        var today = time.TodayInMadrid();
        var written = await db.Set<Account>()
            .Where(a => a.Id == accountId && (a.LastActivityOn != today || a.InactivityWarnedOn != null))
            .ExecuteUpdateAsync(
                set => set
                    .SetProperty(a => a.LastActivityOn, today)
                    .SetProperty(a => a.InactivityWarnedOn, (DateOnly?)null),
                ct)
            .ConfigureAwait(false);
        return written > 0;
    }
}
