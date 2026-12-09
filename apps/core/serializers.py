from rest_framework import serializers

from .models import Branding, validate_hex_color


class BrandingSerializer(serializers.ModelSerializer):
    logo_url = serializers.SerializerMethodField()

    class Meta:
        model = Branding
        fields = ["system_name", "short_name", "institution_name", "motto", "logo_url", "brand_color"]

    def get_logo_url(self, branding):
        if not branding.logo:
            return None
        # Absolute, because the frontend is served from another origin.
        request = self.context.get("request")
        return request.build_absolute_uri(branding.logo.url) if request else branding.logo.url


class BrandColorSerializer(serializers.Serializer):
    brand_color = serializers.CharField(max_length=7, validators=[validate_hex_color])

    def validate_brand_color(self, value):
        return value.lower()
