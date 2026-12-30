using System;
using Microsoft.EntityFrameworkCore.Migrations;
using Npgsql.EntityFrameworkCore.PostgreSQL.Metadata;

#nullable disable

namespace MotoRefugio.Web.Data.Migrations
{
    /// <inheritdoc />
    public partial class AddAccount : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateTable(
                name: "account",
                columns: table => new
                {
                    id = table.Column<long>(type: "bigint", nullable: false)
                        .Annotation("Npgsql:ValueGenerationStrategy", NpgsqlValueGenerationStrategy.IdentityByDefaultColumn),
                    public_id = table.Column<Guid>(type: "uuid", nullable: false),
                    email = table.Column<string>(type: "character varying(254)", maxLength: 254, nullable: false),
                    pseudonym = table.Column<string>(type: "character varying(30)", maxLength: 30, nullable: false),
                    languages = table.Column<string[]>(type: "text[]", nullable: false),
                    interface_language = table.Column<string>(type: "text", nullable: false),
                    bike = table.Column<string>(type: "character varying(80)", maxLength: 80, nullable: true),
                    is_traveller = table.Column<bool>(type: "boolean", nullable: false),
                    is_moderator = table.Column<bool>(type: "boolean", nullable: false),
                    last_activity_on = table.Column<DateOnly>(type: "date", nullable: false),
                    inactivity_warned_on = table.Column<DateOnly>(type: "date", nullable: true),
                    notifications_opt_out = table.Column<bool>(type: "boolean", nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("pk_account", x => x.id);
                    table.CheckConstraint("ck_account_interface_language", "interface_language IN ('es', 'it', 'en')");
                    table.CheckConstraint("ck_account_languages_not_empty", "cardinality(languages) >= 1");
                    table.CheckConstraint("ck_account_pseudonym_length", "char_length(pseudonym) >= 3");
                });

            migrationBuilder.CreateIndex(
                name: "ix_account_public_id",
                table: "account",
                column: "public_id",
                unique: true);

            // Expression indexes live outside the model snapshot (EF Core cannot model them).
            migrationBuilder.Sql("CREATE UNIQUE INDEX ux_account_email_lower ON account (lower(email));");
            migrationBuilder.Sql("CREATE UNIQUE INDEX ux_account_pseudonym_lower ON account (lower(pseudonym));");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("DROP INDEX IF EXISTS ux_account_pseudonym_lower;");
            migrationBuilder.Sql("DROP INDEX IF EXISTS ux_account_email_lower;");

            migrationBuilder.DropTable(
                name: "account");
        }
    }
}
