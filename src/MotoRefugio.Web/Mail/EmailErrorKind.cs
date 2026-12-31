using System.Net.Sockets;
using MailKit;
using MailKit.Net.Smtp;

namespace MotoRefugio.Web.Mail;

/// <summary>Maps a send failure to a short class name; never the provider's message.</summary>
public static class EmailErrorKind
{
    public const string Smtp5xx = "smtp_5xx";
    public const string Smtp4xx = "smtp_4xx";
    public const string Timeout = "timeout";
    public const string Connection = "connection";
    public const string Auth = "auth";
    public const string Other = "error";

    public static string From(Exception ex)
    {
        ArgumentNullException.ThrowIfNull(ex);
        return ex switch
        {
            SmtpCommandException c when (int)c.StatusCode >= 500 => Smtp5xx,
            SmtpCommandException c when (int)c.StatusCode >= 400 => Smtp4xx,
            TimeoutException => Timeout,
            MailKit.Security.AuthenticationException or System.Security.Authentication.AuthenticationException => Auth,
            IOException or SocketException or ProtocolException => Connection,
            _ => Other,
        };
    }
}
