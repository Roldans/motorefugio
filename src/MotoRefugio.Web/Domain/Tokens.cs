using System.Security.Cryptography;
using System.Text;
using MotoRefugio.Web.Configuration;

namespace MotoRefugio.Web.Domain;

/// <summary>Random tokens, their stored hashes and the keyed hash used by the abuse log.</summary>
public static class Tokens
{
    public const int TokenBytes = 32;

    /// <summary>Length of a base64url string of <see cref="TokenBytes"/> bytes, without padding.</summary>
    public const int TokenLength = 43;

    public const int HashBytes = 32;

    public static string NewToken()
        => Base64Url(RandomNumberGenerator.GetBytes(TokenBytes));

    /// <summary>True when the value has the exact shape <see cref="NewToken"/> produces. Cheap check before any lookup.</summary>
    public static bool IsWellFormed(string? value)
    {
        if (value is null || value.Length != TokenLength)
        {
            return false;
        }

        foreach (var c in value)
        {
            var ok = c is >= 'A' and <= 'Z' or >= 'a' and <= 'z' or >= '0' and <= '9' or '-' or '_';
            if (!ok)
            {
                return false;
            }
        }

        // 43 characters carry 258 bits; the last character may only use the top 4 bits.
        return "AEIMQUYcgkosw048".Contains(value[^1], StringComparison.Ordinal);
    }

    public static byte[] Hash(string token)
    {
        ArgumentNullException.ThrowIfNull(token);
        return SHA256.HashData(Encoding.UTF8.GetBytes(token));
    }

    public static bool FixedTimeEquals(ReadOnlySpan<byte> left, ReadOnlySpan<byte> right)
        => CryptographicOperations.FixedTimeEquals(left, right);

    /// <summary>HMAC-SHA256 of the value under the abuse key. Errors name the setting only, never its value.</summary>
    public static byte[] HashKey(string? abuseKey, string value)
    {
        ArgumentNullException.ThrowIfNull(value);
        if (string.IsNullOrWhiteSpace(abuseKey) || abuseKey.Length < AppSettingsValidator.MinAbuseKeyLength)
        {
            throw new ArgumentException("Security:AbuseKey is missing or too short.", nameof(abuseKey));
        }

        return HMACSHA256.HashData(Encoding.UTF8.GetBytes(abuseKey), Encoding.UTF8.GetBytes(value));
    }

    private static string Base64Url(ReadOnlySpan<byte> bytes)
        => Convert.ToBase64String(bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_');
}
