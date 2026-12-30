using MotoRefugio.Web.Data;
using Xunit;

namespace MotoRefugio.UnitTests.Data;

public class SnakeCaseTests
{
    [Theory]
    [InlineData("Account", "account")]
    [InlineData("PublicId", "public_id")]
    [InlineData("LastActivityOn", "last_activity_on")]
    [InlineData("PK_Account", "pk_account")]
    [InlineData("IX_account_PublicId", "ix_account_public_id")]
    [InlineData("FK_ConsentRecord_Account_AccountId", "fk_consent_record_account_account_id")]
    [InlineData("KeyHash", "key_hash")]
    [InlineData("Is18Plus", "is18_plus")]
    [InlineData("HTTPServer", "http_server")]
    [InlineData("already_snake", "already_snake")]
    public void From_ConvertsToSnakeCase(string input, string expected)
        => Assert.Equal(expected, SnakeCase.From(input));

    [Fact]
    public void From_EmptyName_Throws() => Assert.Throws<ArgumentException>(() => SnakeCase.From(string.Empty));
}
