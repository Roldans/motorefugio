using MimeKit;

namespace MotoRefugio.Web.Mail;

/// <summary>Development sink: prints a one-line summary without addresses, subject or body.</summary>
public sealed class ConsoleEmailSender(TimeProvider time, TextWriter? summary = null) : IEmailSender
{
    public async Task SendAsync(MimeMessage message, CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(message);
        EmailHeaders.ApplyCommon(message, time);
        await (summary ?? Console.Out).WriteLineAsync(
            $"[email] captured message {message.MessageId} ({message.To.Count + message.Cc.Count + message.Bcc.Count} recipient(s))").ConfigureAwait(false);
    }
}
