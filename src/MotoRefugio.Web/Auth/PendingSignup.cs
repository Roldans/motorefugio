using System.Globalization;
using Microsoft.AspNetCore.DataProtection;

namespace MotoRefugio.Web.Auth;

/// <summary>
/// Carries a verified, not-yet-registered email from the link page to the signup page. The value is
/// protected (purpose signup.v1) and valid for 30 minutes.
/// </summary>
public sealed class PendingSignup(IDataProtectionProvider provider, TimeProvider time)
{
    public const string Purpose = "signup.v1";

    public static readonly TimeSpan Lifetime = TimeSpan.FromMinutes(30);

    private readonly IDataProtector _protector = provider.CreateProtector(Purpose);

    public string Protect(string email)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(email);
        var expires = time.GetUtcNow().Add(Lifetime).ToUnixTimeSeconds();
        return _protector.Protect(expires.ToString(CultureInfo.InvariantCulture) + "\n" + email);
    }

    /// <summary>The email, or null when the value is missing, tampered with or expired.</summary>
    public string? Unprotect(string? value)
    {
        if (string.IsNullOrEmpty(value))
        {
            return null;
        }

        string plain;
        try
        {
            plain = _protector.Unprotect(value);
        }
        catch (System.Security.Cryptography.CryptographicException)
        {
            return null;
        }

        var split = plain.IndexOf('\n', StringComparison.Ordinal);
        if (split <= 0
            || !long.TryParse(plain.AsSpan(0, split), NumberStyles.None, CultureInfo.InvariantCulture, out var expires)
            || time.GetUtcNow().ToUnixTimeSeconds() >= expires)
        {
            return null;
        }

        return plain[(split + 1)..];
    }
}
