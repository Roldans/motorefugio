using Microsoft.Extensions.DependencyInjection;
using MimeKit;
using MotoRefugio.IntegrationTests.Infrastructure;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Mail;
using MotoRefugio.Web.Requests;
using Xunit;

namespace MotoRefugio.IntegrationTests.Mail;

// E06 to E09 and E11 render in all three languages with only the FR-027 data and no address of the other person (T080).
public class RequestEmailTemplateTests(AppFactory factory) : IClassFixture<AppFactory>
{
    private const long RequestId = 4242;

    private static CancellationToken Ct => TestContext.Current.CancellationToken;

    private static readonly DateOnly Arrival = new(2027, 2, 10);

    private static readonly DateOnly Departure = new(2027, 2, 12);

    public static TheoryData<string, string, string, string> Cases => new()
    {
        { RequestEmails.NewTemplate, "es", "Nueva solicitud de alojamiento", "quiere alojarse contigo" },
        { RequestEmails.NewTemplate, "it", "Nuova richiesta di ospitalità", "vorrebbe essere ospitato da te" },
        { RequestEmails.NewTemplate, "en", "New request to stay", "would like to stay with you" },
        { RequestEmails.AcceptedTemplate, "es", "Tu solicitud ha sido aceptada", "ha aceptado tu solicitud" },
        { RequestEmails.AcceptedTemplate, "it", "La tua richiesta è stata accettata", "ha accettato la tua richiesta" },
        { RequestEmails.AcceptedTemplate, "en", "Your request was accepted", "accepted your request to stay" },
        { RequestEmails.DeclinedTemplate, "es", "Tu solicitud ha sido rechazada", "ha sido rechazada" },
        { RequestEmails.DeclinedTemplate, "it", "La tua richiesta è stata rifiutata", "è stata rifiutata" },
        { RequestEmails.DeclinedTemplate, "en", "Your request was declined", "was declined" },
        { RequestEmails.ExpiredTemplate, "es", "Tu solicitud ha caducado", "no recibió respuesta" },
        { RequestEmails.ExpiredTemplate, "it", "La tua richiesta è scaduta", "non ha ricevuto risposta" },
        { RequestEmails.ExpiredTemplate, "en", "Your request expired", "got no answer" },
        { RequestEmails.StayCancelledTemplate, "es", "Se ha cancelado una estancia", "ha sido cancelada" },
        { RequestEmails.StayCancelledTemplate, "it", "Un soggiorno è stato annullato", "è stato annullato" },
        { RequestEmails.StayCancelledTemplate, "en", "A stay was cancelled", "was cancelled" },
    };

    [Theory]
    [MemberData(nameof(Cases))]
    public async Task EachTemplate_RendersInTheRecipientsLanguage_WithDatesAndNoOtherAddress(
        string template, string language, string subject, string bodyPart)
    {
        TestEnvironment.RequireDatabase();
        var host = await AuthTestSupport.AddAccountAsync(factory, b => b.WithInterfaceLanguage(language).WithLanguages(language));
        var traveller = await RequestTestSupport.AddTravellerAsync(factory, b => b.WithInterfaceLanguage(language).WithLanguages(language));
        var request = new ContactRequest
        {
            Id = RequestId,
            HostId = host.Id,
            TravellerId = traveller.Id,
            ArrivalOn = Arrival,
            DepartureOn = Departure,
            People = 2,
            Message = "Two riders & one <small> bike.",
        };
        var outbox = factory.Services.GetRequiredService<InMemoryEmailSender>();
        var before = outbox.Sent.Count;
        var recipient = template == RequestEmails.NewTemplate ? host : traveller;
        var other = recipient == host ? traveller : host;

        using (var scope = factory.Services.CreateScope())
        {
            var emails = scope.ServiceProvider.GetRequiredService<RequestEmails>();
            await (template switch
            {
                RequestEmails.NewTemplate => emails.SendNewAsync(request, Ct),
                RequestEmails.AcceptedTemplate => emails.SendAcceptedAsync(request, Ct),
                RequestEmails.DeclinedTemplate => emails.SendDeclinedAsync(request, Ct),
                RequestEmails.ExpiredTemplate => emails.SendExpiredAsync(request, Ct),
                _ => emails.SendStayCancelledAsync(recipient.Id, Arrival, Departure, Ct),
            });
        }

        var mail = Assert.Single(outbox.Sent.Skip(before));
        Assert.Equal(recipient.Email, Assert.Single(mail.To.Mailboxes).Address);
        Assert.Equal(subject, mail.Subject);
        var html = mail.HtmlBody ?? string.Empty;
        Assert.Contains(bodyPart, System.Net.WebUtility.HtmlDecode(html), StringComparison.Ordinal);
        Assert.Contains("2027-02-10", html, StringComparison.Ordinal);
        Assert.Contains("2027-02-12", html, StringComparison.Ordinal);
        Assert.DoesNotContain("EmailRequest", html, StringComparison.Ordinal);
        Assert.DoesNotContain(other.Email, mail.ToString(), StringComparison.Ordinal);
        Assert.DoesNotContain(other.Email, html, StringComparison.Ordinal);
        Assert.Null(mail.Headers["List-Unsubscribe"]);
        Assert.Contains("/s/", html, StringComparison.Ordinal);
        AssertTemplateSpecifics(template, html, other, request);
    }

    private static void AssertTemplateSpecifics(string template, string html, Account other, ContactRequest request)
    {
        switch (template)
        {
            case RequestEmails.NewTemplate:
                Assert.Contains(other.Pseudonym, html, StringComparison.Ordinal);
                Assert.Contains("Two riders &amp; one &lt;small&gt; bike.", html, StringComparison.Ordinal);
                Assert.Contains("2", html, StringComparison.Ordinal);
                // The request page is T075; until then its sign-in link falls back to the home page, so the target is not asserted.
                Assert.Equal(2, System.Text.RegularExpressions.Regex.Matches(html, "/s/[A-Za-z0-9_-]+", System.Text.RegularExpressions.RegexOptions.CultureInvariant, TimeSpan.FromSeconds(2)).Select(m => m.Value).Distinct(StringComparer.Ordinal).Count());
                break;
            case RequestEmails.AcceptedTemplate:
                Assert.Contains(other.Pseudonym, html, StringComparison.Ordinal);
                Assert.DoesNotContain("Two riders", html, StringComparison.Ordinal);
                break;
            default:
                Assert.DoesNotContain(other.Pseudonym, html, StringComparison.Ordinal);
                Assert.DoesNotContain("Two riders", html, StringComparison.Ordinal);
                break;
        }
    }

    [Fact]
    public void EveryRequestTemplate_ExistsInAllThreeLanguages()
    {
        var root = FindRepositoryRoot();
        foreach (var template in new[]
            { RequestEmails.NewTemplate, RequestEmails.AcceptedTemplate, RequestEmails.DeclinedTemplate, RequestEmails.ExpiredTemplate, RequestEmails.StayCancelledTemplate })
        {
            foreach (var language in new[] { "en", "es", "it" })
            {
                Assert.True(File.Exists(Path.Combine(root, "src", "MotoRefugio.Web", "Emails", template, language + ".cshtml")), $"{template}/{language}");
            }
        }
    }

    private static string FindRepositoryRoot()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "MotoRefugio.sln")))
        {
            dir = dir.Parent;
        }

        return dir?.FullName ?? throw new InvalidOperationException("The repository root was not found.");
    }
}
