namespace MotoRefugio.Web.Mail;

public enum EmailKind
{
    /// <summary>Always sent: magic links, warnings, deletion and moderation outcomes, anything closing a request or stay.</summary>
    Transactional,

    /// <summary>Suppressed when the recipient has set NotificationsOptOut; carries the unsubscribe link.</summary>
    Notification,
}
