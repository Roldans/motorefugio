using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Mail;

/// <summary>What the renderer needs to build one email.</summary>
/// <param name="TemplateId">Folder under Emails/, letters, digits and underscores (for example "preview" or "E01_magic_link").</param>
/// <param name="Kind">Transactional or notification.</param>
/// <param name="ToAddress">Recipient address; used only in the To header.</param>
/// <param name="Subject">Already localised by the caller.</param>
/// <param name="Recipient">The account holder, or null when the recipient has no account.</param>
/// <param name="Language">Used only when <paramref name="Recipient"/> is null.</param>
/// <param name="IncludeAccountLink">False for E17 account_deleted; the link also needs a recipient and an account URL.</param>
/// <param name="AccountUrl">Absolute account-page URL (an email sign-in link, built by the caller).</param>
/// <param name="UnsubscribeUrl">Absolute unsubscribe URL; required for a notification.</param>
/// <param name="ActionUrl">Absolute URL of the one action the email asks for (for example a sign-in link).</param>
/// <param name="Reason">Free text a template shows to the recipient (for example a rejection reason); encoded by Razor.</param>
public sealed record EmailRequest(
    string TemplateId,
    EmailKind Kind,
    string ToAddress,
    string Subject,
    Account? Recipient = null,
    string? Language = null,
    bool IncludeAccountLink = true,
    string? AccountUrl = null,
    string? UnsubscribeUrl = null,
    string? ActionUrl = null,
    string? Reason = null);

/// <summary>Model handed to the Razor templates.</summary>
public sealed record EmailViewModel(
    string Language,
    EmailKind Kind,
    string PrivacyUrl,
    string ContactAddress,
    string? AccountUrl,
    string? UnsubscribeUrl,
    string? ActionUrl = null,
    string? Reason = null);
