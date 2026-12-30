using MimeKit;

namespace MotoRefugio.Web.Mail;

public interface IEmailSender
{
    Task SendAsync(MimeMessage message, CancellationToken cancellationToken);
}
