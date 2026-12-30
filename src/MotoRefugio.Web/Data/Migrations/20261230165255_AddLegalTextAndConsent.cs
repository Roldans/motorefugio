using System;
using Microsoft.EntityFrameworkCore.Migrations;
using Npgsql.EntityFrameworkCore.PostgreSQL.Metadata;

#nullable disable

#pragma warning disable CA1814 // Prefer jagged arrays over multidimensional

namespace MotoRefugio.Web.Data.Migrations
{
    /// <inheritdoc />
    public partial class AddLegalTextAndConsent : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateTable(
                name: "legal_text_version",
                columns: table => new
                {
                    id = table.Column<long>(type: "bigint", nullable: false)
                        .Annotation("Npgsql:ValueGenerationStrategy", NpgsqlValueGenerationStrategy.IdentityByDefaultColumn),
                    document = table.Column<string>(type: "text", nullable: false),
                    version = table.Column<string>(type: "text", nullable: false),
                    published_on = table.Column<DateOnly>(type: "date", nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("pk_legal_text_version", x => x.id);
                    table.CheckConstraint("ck_legal_text_version_document", "document IN ('privacy_notice', 'cookie_notice', 'terms', 'community_rules')");
                });

            migrationBuilder.CreateTable(
                name: "consent_record",
                columns: table => new
                {
                    id = table.Column<long>(type: "bigint", nullable: false)
                        .Annotation("Npgsql:ValueGenerationStrategy", NpgsqlValueGenerationStrategy.IdentityByDefaultColumn),
                    account_id = table.Column<long>(type: "bigint", nullable: false),
                    kind = table.Column<string>(type: "text", nullable: false),
                    legal_text_version_id = table.Column<long>(type: "bigint", nullable: true),
                    accepted_at = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("pk_consent_record", x => x.id);
                    table.CheckConstraint("ck_consent_record_kind", "kind IN ('privacy_notice', 'terms', 'listing_publication', 'age_18_plus')");
                    table.ForeignKey(
                        name: "fk_consent_record_account_account_id",
                        column: x => x.account_id,
                        principalTable: "account",
                        principalColumn: "id",
                        onDelete: ReferentialAction.Cascade);
                    table.ForeignKey(
                        name: "fk_consent_record_legal_text_version_legal_text_version_id",
                        column: x => x.legal_text_version_id,
                        principalTable: "legal_text_version",
                        principalColumn: "id",
                        onDelete: ReferentialAction.Restrict);
                });

            migrationBuilder.InsertData(
                table: "legal_text_version",
                columns: new[] { "id", "document", "published_on", "version" },
                values: new object[,]
                {
                    { 1L, "privacy_notice", new DateOnly(2026, 12, 30), "draft" },
                    { 2L, "cookie_notice", new DateOnly(2026, 12, 30), "draft" },
                    { 3L, "terms", new DateOnly(2026, 12, 30), "draft" },
                    { 4L, "community_rules", new DateOnly(2026, 12, 30), "draft" }
                });

            // Seeded rows carry explicit ids, so move the identity sequence past them.
            migrationBuilder.Sql(
                "SELECT setval(pg_get_serial_sequence('legal_text_version', 'id'), (SELECT max(id) FROM legal_text_version));");

            migrationBuilder.CreateIndex(
                name: "ix_consent_record_account_id",
                table: "consent_record",
                column: "account_id");

            migrationBuilder.CreateIndex(
                name: "ix_consent_record_legal_text_version_id",
                table: "consent_record",
                column: "legal_text_version_id");

            migrationBuilder.CreateIndex(
                name: "ix_legal_text_version_document_version",
                table: "legal_text_version",
                columns: new[] { "document", "version" },
                unique: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "consent_record");

            migrationBuilder.DropTable(
                name: "legal_text_version");
        }
    }
}
