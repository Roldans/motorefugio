namespace MotoRefugio.Web.Mail;

/// <summary>What the retry log may record about a send: the template and the recipient account, never the address.</summary>
public sealed record EmailContext(string TemplateId, long? RecipientAccountId)
{
    public static EmailContext Unknown { get; } = new("unknown", null);
}
