using System.Globalization;
using System.Security.Cryptography;
using Microsoft.AspNetCore.DataProtection;

namespace MotoRefugio.Web.Mail;

/// <summary>
/// The protected value of the unsubscribe link <c>/u/{token}</c>: an account's PublicId under the Data Protection
/// purpose <c>unsubscribe.v1</c>. It carries no email and never expires (RFC 8058 links must keep working).
/// </summary>
public sealed class UnsubscribeTokens(IDataProtectionProvider provider)
{
    public const string Purpose = "unsubscribe.v1";

    public const int MaxTokenLength = 300;

    private readonly IDataProtector _protector = provider.CreateProtector(Purpose);

    public string Protect(Guid publicId) => _protector.Protect(publicId.ToString("N", CultureInfo.InvariantCulture));

    /// <summary>The PublicId inside a token, or null when the token is empty, too long, tampered with or made for another purpose.</summary>
    public Guid? Unprotect(string? token)
    {
        if (string.IsNullOrEmpty(token) || token.Length > MaxTokenLength)
        {
            return null;
        }

        try
        {
            var text = _protector.Unprotect(token);
            return Guid.TryParseExact(text, "N", out var id) ? id : null;
        }
        catch (Exception ex) when (ex is CryptographicException or FormatException)
        {
            return null;
        }
    }
}
