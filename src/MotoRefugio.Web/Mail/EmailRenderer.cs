using System.Globalization;
using System.Net;
using System.Text.RegularExpressions;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.Abstractions;
using Microsoft.AspNetCore.Mvc.ModelBinding;
using Microsoft.AspNetCore.Mvc.Razor;
using Microsoft.AspNetCore.Mvc.Rendering;
using Microsoft.AspNetCore.Mvc.ViewFeatures;
using Microsoft.AspNetCore.Routing;
using Microsoft.Extensions.Options;
using MimeKit;
using MotoRefugio.Web.Configuration;
using MotoRefugio.Web.Web;

namespace MotoRefugio.Web.Mail;

public sealed partial class EmailRenderer(
    IRazorViewEngine viewEngine,
    ITempDataProvider tempDataProvider,
    IServiceScopeFactory scopeFactory,
    IOptions<EmailOptions> options,
    TimeProvider time)
{
    [GeneratedRegex("^[A-Za-z0-9_]+$")]
    private static partial Regex TemplateIdPattern();

    [GeneratedRegex("<[^>]*>")]
    private static partial Regex TagPattern();

    /// <summary>Renders the email, or returns null when a notification must be suppressed (opt-out).</summary>
    public async Task<MimeMessage?> RenderAsync(EmailRequest request, CancellationToken cancellationToken = default)
    {
        ArgumentNullException.ThrowIfNull(request);
        if (request.Kind == EmailKind.Notification && request.Recipient is { NotificationsOptOut: true })
        {
            return null;
        }

        if (!TemplateIdPattern().IsMatch(request.TemplateId))
        {
            throw new ArgumentException("TemplateId must contain only letters, digits and underscores.", nameof(request));
        }

        if (request.Kind == EmailKind.Notification && string.IsNullOrWhiteSpace(request.UnsubscribeUrl))
        {
            throw new ArgumentException("A notification email needs an unsubscribe URL.", nameof(request));
        }

        ValidateHeaderInputs(request);

        var settings = options.Value;
        var baseUrl = RequireSetting(settings.PublicBaseUrl, "Email:PublicBaseUrl").TrimEnd('/');
        var contact = RequireSetting(settings.ContactAddress, "Email:ContactAddress");
        var language = PickLanguage(request);
        var model = new EmailViewModel(
            language,
            request.Kind,
            $"{baseUrl}/{language}/legal/privacy_notice/",
            contact,
            request.IncludeAccountLink && request.Recipient is not null ? request.AccountUrl : null,
            request.Kind == EmailKind.Notification ? request.UnsubscribeUrl : null,
            request.ActionUrl,
            request.Reason,
            request.Summary);

        var html = await RenderViewAsync($"/Emails/{request.TemplateId}/{language}.cshtml", model, language, cancellationToken)
            .ConfigureAwait(false);

        var message = new MimeMessage();
        message.From.Add(MailboxAddress.Parse(settings.FromAddress));
        message.To.Add(MailboxAddress.Parse(request.ToAddress));
        message.MessageId = MimeKit.Utils.MimeUtils.GenerateMessageId(MailboxAddress.Parse(settings.FromAddress).Domain);
        message.Subject = request.Subject;
        message.Body = new BodyBuilder { HtmlBody = html, TextBody = ToText(html) }.ToMessageBody();
        if (model.UnsubscribeUrl is not null)
        {
            message.Headers.Add("List-Unsubscribe", $"<{model.UnsubscribeUrl}>");
            message.Headers.Add("List-Unsubscribe-Post", "List-Unsubscribe=One-Click");
        }

        EmailHeaders.ApplyCommon(message, time);
        return message;
    }

    private static void ValidateHeaderInputs(EmailRequest request)
    {
        if (request.Subject is not null && request.Subject.AsSpan().IndexOfAny('\r', '\n') >= 0)
        {
            throw new ArgumentException("Subject must not contain line breaks.", nameof(request));
        }

        RequireAbsoluteHttpUrl(request.UnsubscribeUrl, "UnsubscribeUrl");
        RequireAbsoluteHttpUrl(request.AccountUrl, "AccountUrl");
        RequireAbsoluteHttpUrl(request.ActionUrl, "ActionUrl");
    }

    private static void RequireAbsoluteHttpUrl(string? value, string name)
    {
        if (string.IsNullOrEmpty(value))
        {
            return;
        }

        var valid = Uri.TryCreate(value, UriKind.Absolute, out var uri)
            && (uri.Scheme == Uri.UriSchemeHttp || uri.Scheme == Uri.UriSchemeHttps)
            && value.IndexOfAny(['\r', '\n', '<', '>']) < 0;
        if (!valid)
        {
            throw new ArgumentException($"{name} must be an absolute http or https URL.", "request");
        }
    }

    private static string PickLanguage(EmailRequest request)
    {
        var language = request.Recipient?.InterfaceLanguage ?? request.Language;
        return SupportedLanguages.IsSupported(language) ? language! : SupportedLanguages.Default;
    }

    private static string RequireSetting(string? value, string key)
        => string.IsNullOrWhiteSpace(value)
            ? throw new InvalidOperationException($"{key} must be set to render an email.")
            : value;

    private static string ToText(string html)
    {
        var withBreaks = html.Replace("</p>", "\n\n", StringComparison.OrdinalIgnoreCase)
            .Replace("<br>", "\n", StringComparison.OrdinalIgnoreCase)
            .Replace("<br/>", "\n", StringComparison.OrdinalIgnoreCase);
        return WebUtility.HtmlDecode(TagPattern().Replace(withBreaks, string.Empty)).Trim();
    }

    private async Task<string> RenderViewAsync(string path, EmailViewModel model, string language, CancellationToken ct)
    {
        var found = viewEngine.GetView(executingFilePath: null, viewPath: path, isMainPage: false);
        if (!found.Success)
        {
            throw new InvalidOperationException($"Email template '{path}' was not found.");
        }

        using var scope = scopeFactory.CreateScope();
        var httpContext = new DefaultHttpContext { RequestServices = scope.ServiceProvider, RequestAborted = ct };
        var actionContext = new ActionContext(httpContext, new RouteData(), new ActionDescriptor());
        var viewData = new ViewDataDictionary<EmailViewModel>(new EmptyModelMetadataProvider(), new ModelStateDictionary())
        {
            Model = model,
        };
        using var writer = new StringWriter(CultureInfo.InvariantCulture);
        var viewContext = new ViewContext(
            actionContext, found.View, viewData, new TempDataDictionary(httpContext, tempDataProvider), writer, new HtmlHelperOptions());

        var previous = CultureInfo.CurrentUICulture;
        CultureInfo.CurrentUICulture = CultureInfo.GetCultureInfo(language);
        try
        {
            await found.View.RenderAsync(viewContext).ConfigureAwait(false);
        }
        finally
        {
            CultureInfo.CurrentUICulture = previous;
        }

        return writer.ToString();
    }
}
