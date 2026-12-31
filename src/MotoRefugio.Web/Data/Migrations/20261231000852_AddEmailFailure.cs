using System;
using Microsoft.EntityFrameworkCore.Migrations;
using Npgsql.EntityFrameworkCore.PostgreSQL.Metadata;

#nullable disable

namespace MotoRefugio.Web.Data.Migrations
{
    /// <inheritdoc />
    public partial class AddEmailFailure : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateTable(
                name: "email_failure",
                columns: table => new
                {
                    id = table.Column<long>(type: "bigint", nullable: false)
                        .Annotation("Npgsql:ValueGenerationStrategy", NpgsqlValueGenerationStrategy.IdentityByDefaultColumn),
                    template_id = table.Column<string>(type: "character varying(50)", maxLength: 50, nullable: false),
                    recipient_account_id = table.Column<long>(type: "bigint", nullable: true),
                    attempts = table.Column<short>(type: "smallint", nullable: false),
                    error_kind = table.Column<string>(type: "character varying(30)", maxLength: 30, nullable: false),
                    failed_at = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("pk_email_failure", x => x.id);
                    table.CheckConstraint("ck_email_failure_attempts", "attempts >= 1");
                    table.ForeignKey(
                        name: "fk_email_failure_account_recipient_account_id",
                        column: x => x.recipient_account_id,
                        principalTable: "account",
                        principalColumn: "id",
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateIndex(
                name: "ix_email_failure_failed_at",
                table: "email_failure",
                column: "failed_at");

            migrationBuilder.CreateIndex(
                name: "ix_email_failure_recipient_account_id",
                table: "email_failure",
                column: "recipient_account_id");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "email_failure");
        }
    }
}
