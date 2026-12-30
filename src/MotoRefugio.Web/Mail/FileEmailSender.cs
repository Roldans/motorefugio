using System.Globalization;
using MimeKit;

namespace MotoRefugio.Web.Mail;

/// <summary>Development sink: writes each message as an .eml file and prints a one-line summary without addresses.</summary>
public sealed class FileEmailSender(string outboxDirectory, TimeProvider time, TextWriter? summary = null) : IEmailSender
{
    public async Task SendAsync(MimeMessage message, CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(message);
        EmailHeaders.ApplyCommon(message, time);
        Directory.CreateDirectory(outboxDirectory);

        var stamp = time.GetUtcNow().ToString("yyyyMMddHHmmssfff", CultureInfo.InvariantCulture);
        var name = $"{stamp}-{Guid.NewGuid():N}.eml";
        var path = Path.Combine(outboxDirectory, name);
        var stream = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None);
        await using (stream.ConfigureAwait(false))
        {
            await message.WriteToAsync(stream, cancellationToken).ConfigureAwait(false);
        }

        await (summary ?? Console.Out).WriteLineAsync(
            $"[email] wrote {name} ({message.To.Count + message.Cc.Count + message.Bcc.Count} recipient(s))").ConfigureAwait(false);
    }
}
