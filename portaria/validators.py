import re
from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _

class ComplexPasswordValidator:
    """
    Validate whether the password contains at least one uppercase letter,
    one lowercase letter, and one special character.
    """
    def validate(self, password, user=None):
        if not re.findall(r'[A-Z]', password):
            raise ValidationError(
                _("A senha deve conter pelo menos uma letra maiúscula."),
                code='password_no_upper',
            )
        if not re.findall(r'[a-z]', password):
            raise ValidationError(
                _("A senha deve conter pelo menos uma letra minúscula."),
                code='password_no_lower',
            )
        if not re.findall(r'[^a-zA-Z0-9]', password):
            raise ValidationError(
                _("A senha deve conter pelo menos um caractere especial."),
                code='password_no_symbol',
            )

    def get_help_text(self):
        return _(
            "Sua senha deve conter pelo menos uma letra maiúscula, "
            "uma letra minúscula e um caractere especial."
        )
