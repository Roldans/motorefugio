using MimeKit;

namespace MotoRefugio.Web.Mail;

public interface IEmailSender
{
    Task SendAsync(MimeMessage message, CancellationToken cancellationToken);

    Task SendAsync(MimeMessage message, EmailContext context, CancellationToken cancellationToken)
        => SendAsync(message, cancellationToken);
}
