using MimeKit;

namespace MotoRefugio.Web.Mail;

public static class EmailHeaders
{
    public const string AutoSubmitted = "Auto-Submitted";
    private const string FallbackDomain = "example.invalid";

    /// <summary>Adds the headers every outgoing message carries. Never adds tracking headers.</summary>
    public static void ApplyCommon(MimeMessage message, TimeProvider time)
    {
        ArgumentNullException.ThrowIfNull(message);
        ArgumentNullException.ThrowIfNull(time);

        message.Headers.Replace(AutoSubmitted, "auto-generated");
        message.Date = time.GetUtcNow();
        if (string.IsNullOrEmpty(message.MessageId))
        {
            var domain = message.From.Mailboxes.FirstOrDefault()?.Domain;
            message.MessageId = MimeKit.Utils.MimeUtils.GenerateMessageId(
                string.IsNullOrWhiteSpace(domain) ? FallbackDomain : domain);
        }
    }
}
