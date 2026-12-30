using Xunit;

namespace MotoRefugio.IntegrationTests.Infrastructure;

public class SyntheticTests
{
    [Fact]
    public void Email_AlwaysEndsWithTheReservedDomain_AndIsUnique()
    {
        var emails = Enumerable.Range(0, 1000).Select(_ => Synthetic.Email()).ToList();
        Assert.All(emails, e => Assert.EndsWith("@example.invalid", e, StringComparison.Ordinal));
        Assert.Equal(1000, emails.Distinct(StringComparer.OrdinalIgnoreCase).Count());
    }

    [Fact]
    public void AccountBuilder_DefaultsAreSyntheticAndValid()
    {
        var account = new AccountBuilder(TimeProvider.System).AsTraveller().AsModerator().WithLanguages("es", "it").Build();
        Assert.EndsWith("@example.invalid", account.Email, StringComparison.Ordinal);
        Assert.True(account.IsTraveller);
        Assert.True(account.IsModerator);
        Assert.Equal(["es", "it"], account.Languages);
    }

    [Fact]
    public void WithEmail_AcceptsTheReservedDomainInAnyCase()
        => Assert.Equal("A@EXAMPLE.INVALID", new AccountBuilder(TimeProvider.System).WithEmail("A@EXAMPLE.INVALID").Build().Email);

    [Fact]
    public void WithEmail_RejectsAnotherDomain()
    {
        var foreign = "x@" + "example" + ".com";
        Assert.Throws<ArgumentException>(() => new AccountBuilder(TimeProvider.System).WithEmail(foreign));
    }
}
