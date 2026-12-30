using System.Text.RegularExpressions;
using Microsoft.Extensions.Options;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Configuration;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Web;

namespace MotoRefugio.Web.Mail;

/// <summary>
/// Builds every link placed in an email (contracts/emails.md rule 2). A site link becomes an email sign-in link for the
/// recipient and the target page. The only exceptions are the legal links, the magic link (made by
/// <see cref="SignInLinkService"/>), the unsubscribe link, and every link in an email to the moderator: emails E02 and E03
/// must use <see cref="ModeratorUrl"/>, never a sign-in link (FR-048). The base URL comes from Email:PublicBaseUrl, never
/// from the Host header.
/// </summary>
public sealed partial class EmailLinkFactory(
    SignInLinkService links, IOptions<EmailOptions> options, UnsubscribeTokens unsubscribe)
{
    [GeneratedRegex("^[a-z][a-z0-9_]*$")]
    private static partial Regex DocumentPattern();

    /// <summary>An absolute sign-in link (kind email_link, valid 7 days) that opens <paramref name="targetPath"/> for the recipient.</summary>
    public async Task<string> SiteLinkAsync(Account recipient, string targetPath, CancellationToken ct = default)
    {
        ArgumentNullException.ThrowIfNull(recipient);
        if (!TargetPaths.IsValidShape(targetPath))
        {
            throw new ArgumentException("The target must be an internal path that starts with a supported language.", nameof(targetPath));
        }

        var token = await links.CreateEmailLinkAsync(recipient, targetPath, ct).ConfigureAwait(false);
        return SignInLinkService.BuildUrl(BaseUrl(), token);
    }

    /// <summary>A plain absolute URL of a legal document; no sign-in.</summary>
    public string LegalUrl(string language, string document)
    {
        if (!SupportedLanguages.IsSupported(language))
        {
            throw new ArgumentException("Unsupported language.", nameof(language));
        }

        if (string.IsNullOrEmpty(document) || !DocumentPattern().IsMatch(document))
        {
            throw new ArgumentException("Invalid legal document name.", nameof(document));
        }

        return $"{BaseUrl()}/{language}/legal/{document}/";
    }

    /// <summary>The unsubscribe link of an account; no sign-in.</summary>
    public string UnsubscribeUrl(Account recipient)
    {
        ArgumentNullException.ThrowIfNull(recipient);
        return $"{BaseUrl()}/u/{unsubscribe.Protect(recipient.PublicId)}";
    }

    /// <summary>A plain absolute URL for an email to the moderator; never a sign-in link and nothing is stored (FR-048).</summary>
    public string ModeratorUrl(string path)
    {
        if (!TargetPaths.IsValidShape(path))
        {
            throw new ArgumentException("The path must be an internal path that starts with a supported language.", nameof(path));
        }

        return BaseUrl() + path;
    }

    private string BaseUrl()
    {
        var value = options.Value.PublicBaseUrl;
        return string.IsNullOrWhiteSpace(value)
            ? throw new InvalidOperationException("Email:PublicBaseUrl must be set to build an email link.")
            : value.TrimEnd('/');
    }
}
