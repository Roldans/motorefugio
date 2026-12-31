using System.Globalization;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Localization;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Mail;
using MotoRefugio.Web.Web;

namespace MotoRefugio.Web.Listings;

/// <summary>
/// Builds and sends E02, E04 and E05. Called only after the database commit. A failure is logged without the address and
/// never reaches the caller: the work was already saved.
/// </summary>
public sealed class ListingEmails(
    AppDbContext db,
    EmailRenderer renderer,
    IEmailSender sender,
    EmailLinkFactory links,
    IStringLocalizer<SharedResource> localizer,
    ILogger<ListingEmails> logger)
{
    private const string PendingTemplate = "E02_listing_pending_mod";
    private const string ApprovedTemplate = "E04_listing_approved";
    private const string RejectedTemplate = "E05_listing_rejected";

    /// <summary>E02 to every moderator account, in its language, with a plain link and never a sign-in link (FR-048).</summary>
    public async Task SendPendingToModeratorsAsync(CancellationToken ct)
    {
        List<Account> moderators;
        try
        {
            moderators = await db.Set<Account>().AsNoTracking().Where(a => a.IsModerator).ToListAsync(ct);
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        {
            logger.LogError("Reading the moderators failed ({ExceptionType}).", ex.GetType().Name);
            return;
        }

        if (moderators.Count == 0)
        {
            logger.LogWarning("A listing is waiting for review but no account holds the moderator role.");
            return;
        }

        foreach (var moderator in moderators)
        {
            await TrySendAsync(PendingTemplate, moderator, async () => new EmailRequest(
                PendingTemplate,
                EmailKind.Transactional,
                moderator.Email,
                Subject(moderator.InterfaceLanguage, "EmailListingPendingSubject"),
                Recipient: moderator,
                IncludeAccountLink: false,
                ActionUrl: links.ModeratorUrl($"/{Language(moderator)}/mod/listings/pending/")), ct);
        }
    }

    public Task SendApprovedAsync(Account host, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(host);
        return TrySendAsync(ApprovedTemplate, host, async () => new EmailRequest(
            ApprovedTemplate,
            EmailKind.Notification,
            host.Email,
            Subject(host.InterfaceLanguage, "EmailListingApprovedSubject"),
            Recipient: host,
            AccountUrl: await links.SiteLinkAsync(host, $"/{Language(host)}/account/", ct),
            UnsubscribeUrl: links.UnsubscribeUrl(host)), ct);
    }

    public Task SendRejectedAsync(Account host, string reason, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(host);
        return TrySendAsync(RejectedTemplate, host, async () => new EmailRequest(
            RejectedTemplate,
            EmailKind.Transactional,
            host.Email,
            Subject(host.InterfaceLanguage, "EmailListingRejectedSubject"),
            Recipient: host,
            AccountUrl: await links.SiteLinkAsync(host, $"/{Language(host)}/account/", ct),
            Reason: reason), ct);
    }

    private async Task TrySendAsync(
        string template, Account recipient, Func<Task<EmailRequest>> build, CancellationToken ct)
    {
        try
        {
            var message = await renderer.RenderAsync(await build(), ct);
            if (message is not null)
            {
                await sender.SendAsync(message, new EmailContext(template, recipient.Id), ct);
            }
        }
        catch (OperationCanceledException)
        {
            throw;
        }
#pragma warning disable CA1031 // The change is already saved; a mail failure must not undo or hide it.
        catch (Exception ex)
#pragma warning restore CA1031
        {
            logger.LogError("Sending {Template} failed ({ExceptionType}).", template, ex.GetType().Name);
        }
    }

    private static string Language(Account account)
        => SupportedLanguages.IsSupported(account.InterfaceLanguage) ? account.InterfaceLanguage : SupportedLanguages.Default;

    private string Subject(string? language, string key)
    {
        var previous = CultureInfo.CurrentUICulture;
        CultureInfo.CurrentUICulture = CultureInfo.GetCultureInfo(
            SupportedLanguages.IsSupported(language) ? language! : SupportedLanguages.Default);
        try
        {
            return localizer[key].Value;
        }
        finally
        {
            CultureInfo.CurrentUICulture = previous;
        }
    }
}
