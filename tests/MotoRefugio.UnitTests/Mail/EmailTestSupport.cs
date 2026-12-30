using MimeKit;

namespace MotoRefugio.UnitTests.Mail;

internal static class EmailTestSupport
{
    public const string RecipientAddress = "rider@example.invalid";

    public static MimeMessage Message(string subject = "Subject line")
    {
        var message = new MimeMessage();
        message.From.Add(MailboxAddress.Parse("no-reply@example.invalid"));
        message.To.Add(MailboxAddress.Parse(RecipientAddress));
        message.Subject = subject;
        message.Body = new TextPart("plain") { Text = "Body text" };
        return message;
    }

    public static string NewTempDirectory() => Path.Combine(Path.GetTempPath(), "mr-mail-" + Guid.NewGuid().ToString("N"));
}
