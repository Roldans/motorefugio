using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Options;
using MotoRefugio.Web.Configuration;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Domain;

namespace MotoRefugio.Web.Auth;

public static class AbuseKinds
{
    public const string SignInRequest = "signin_request";

    public const string Report = "report";

    public const string RequestSent = "request_sent";
}

/// <summary>The single anti-abuse log. Keys are stored only as HMAC-SHA256 hashes, never raw.</summary>
public sealed class AbuseLog(AppDbContext db, TimeProvider time, IOptions<SecurityOptions> security)
{
    /// <summary>The hash stored for a raw key (trimmed, lower-cased with the invariant culture).</summary>
    public byte[] HashFor(string rawKey)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(rawKey);
        var key = security.Value.AbuseKey;
        if (string.IsNullOrWhiteSpace(key) || key.Length < AppSettingsValidator.MinAbuseKeyLength)
        {
            throw new InvalidOperationException("Security:AbuseKey is missing or too short.");
        }

        return Tokens.HashKey(key, rawKey.Trim().ToLowerInvariant());
    }

    public async Task RecordAsync(string kind, string rawKey, CancellationToken ct = default)
    {
        var hash = HashFor(rawKey);
        db.Set<AbuseLogEntry>().Add(new AbuseLogEntry { Kind = kind, KeyHash = hash, CreatedAt = time.GetUtcNow() });
        await db.SaveChangesAsync(ct).ConfigureAwait(false);
    }

    public async Task<int> CountSinceAsync(string kind, string rawKey, DateTimeOffset since, CancellationToken ct = default)
    {
        var hash = HashFor(rawKey);
        return await db.Set<AbuseLogEntry>()
            .CountAsync(e => e.Kind == kind && e.KeyHash == hash && e.CreatedAt >= since, ct)
            .ConfigureAwait(false);
    }
}
