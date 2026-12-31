using System.Globalization;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Localization;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Mail;
using MotoRefugio.Web.Web;

namespace MotoRefugio.Web.Requests;

/// <summary>
/// Builds and sends E06 to E09 and E11. Called only after the database commit. A failure is logged without the address and
/// never reaches the caller: the work was already saved. Only FR-027 data goes in: pseudonym, dates, people, message.
/// </summary>
public sealed class RequestEmails(
    AppDbContext db,
    EmailRenderer renderer,
    IEmailSender sender,
    EmailLinkFactory links,
    IStringLocalizer<SharedResource> localizer,
    ILogger<RequestEmails> logger)
{
    public const string NewTemplate = "E06_request_new";
    public const string AcceptedTemplate = "E07_request_accepted";
    public const string DeclinedTemplate = "E08_request_declined";
    public const string ExpiredTemplate = "E09_request_expired";
    public const string StayCancelledTemplate = "E11_stay_cancelled";

    /// <summary>E06 to the host, with a sign-in link to the request page. Reply-To is added with the relay (T084).</summary>
    public Task SendNewAsync(ContactRequest request, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(request);
        return TrySendAsync(NewTemplate, request.HostId, async host => new EmailRequest(
            NewTemplate,
            EmailKind.Transactional,
            host.Email,
            Subject(host, "EmailRequestNewSubject"),
            Recipient: host,
            AccountUrl: await AccountLinkAsync(host, ct),
            ActionUrl: await links.SiteLinkAsync(host, $"/{Language(host)}/requests/{request.Id.ToString(CultureInfo.InvariantCulture)}/", ct),
            Summary: new RequestSummary(await PseudonymAsync(request.TravellerId, ct), request.ArrivalOn, request.DepartureOn, request.People, request.Message)), ct);
    }

    /// <summary>E07 to the traveller, with a sign-in link to the request page.</summary>
    public Task SendAcceptedAsync(ContactRequest request, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(request);
        return TrySendAsync(AcceptedTemplate, request.TravellerId, async traveller => new EmailRequest(
            AcceptedTemplate,
            EmailKind.Transactional,
            traveller.Email,
            Subject(traveller, "EmailRequestAcceptedSubject"),
            Recipient: traveller,
            AccountUrl: await AccountLinkAsync(traveller, ct),
            ActionUrl: await links.SiteLinkAsync(traveller, $"/{Language(traveller)}/requests/{request.Id.ToString(CultureInfo.InvariantCulture)}/", ct),
            Summary: new RequestSummary(await PseudonymAsync(request.HostId, ct), request.ArrivalOn, request.DepartureOn, request.People)), ct);
    }

    /// <summary>E08 to the traveller. It never says why (a block must stay private, FR-018).</summary>
    public Task SendDeclinedAsync(ContactRequest request, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(request);
        return TrySendAsync(DeclinedTemplate, request.TravellerId, async traveller => new EmailRequest(
            DeclinedTemplate,
            EmailKind.Transactional,
            traveller.Email,
            Subject(traveller, "EmailRequestDeclinedSubject"),
            Recipient: traveller,
            AccountUrl: await AccountLinkAsync(traveller, ct),
            Summary: new RequestSummary(null, request.ArrivalOn, request.DepartureOn)), ct);
    }

    /// <summary>E09 to the traveller whose request expired unanswered.</summary>
    public Task SendExpiredAsync(ContactRequest request, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(request);
        return TrySendAsync(ExpiredTemplate, request.TravellerId, async traveller => new EmailRequest(
            ExpiredTemplate,
            EmailKind.Transactional,
            traveller.Email,
            Subject(traveller, "EmailRequestExpiredSubject"),
            Recipient: traveller,
            AccountUrl: await AccountLinkAsync(traveller, ct),
            Summary: new RequestSummary(null, request.ArrivalOn, request.DepartureOn)), ct);
    }

    /// <summary>E11 to the other party of a cancelled stay.</summary>
    public Task SendStayCancelledAsync(long recipientId, DateOnly arrivalOn, DateOnly departureOn, CancellationToken ct)
        => TrySendAsync(StayCancelledTemplate, recipientId, async recipient => new EmailRequest(
            StayCancelledTemplate,
            EmailKind.Transactional,
            recipient.Email,
            Subject(recipient, "EmailStayCancelledSubject"),
            Recipient: recipient,
            AccountUrl: await AccountLinkAsync(recipient, ct),
            Summary: new RequestSummary(null, arrivalOn, departureOn)), ct);

    private string Subject(Account account, string key)
    {
        var previous = CultureInfo.CurrentUICulture;
        CultureInfo.CurrentUICulture = CultureInfo.GetCultureInfo(Language(account));
        try
        {
            return localizer[key].Value;
        }
        finally
        {
            CultureInfo.CurrentUICulture = previous;
        }
    }

    private async Task TrySendAsync(
        string template, long recipientId, Func<Account, Task<EmailRequest>> build, CancellationToken ct)
    {
        try
        {
            var recipient = await db.Set<Account>().AsNoTracking().FirstOrDefaultAsync(a => a.Id == recipientId, ct);
            if (recipient is null)
            {
                return;
            }

            var message = await renderer.RenderAsync(await build(recipient), ct);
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

    private Task<string> AccountLinkAsync(Account recipient, CancellationToken ct)
        => links.SiteLinkAsync(recipient, $"/{Language(recipient)}/account/", ct);

    private async Task<string?> PseudonymAsync(long accountId, CancellationToken ct)
        => await db.Set<Account>().AsNoTracking().Where(a => a.Id == accountId).Select(a => a.Pseudonym).FirstOrDefaultAsync(ct);

    private static string Language(Account account)
        => SupportedLanguages.IsSupported(account.InterfaceLanguage) ? account.InterfaceLanguage : SupportedLanguages.Default;
}
