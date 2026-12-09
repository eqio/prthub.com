from prthub import launch

from .models import ModelPrice, ModelRoute


def get_route(task):
    defaults = launch.DEFAULT_MODEL_ROUTES[task]
    route, _ = ModelRoute.objects.get_or_create(
        task=task, defaults={"provider": defaults["provider"], "model": defaults["model"],
                             "max_output_tokens": defaults["max_output_tokens"]})
    return route


def ensure_defaults():
    for task in launch.DEFAULT_MODEL_ROUTES:
        get_route(task)
    for model, p in launch.DEFAULT_MODEL_PRICES.items():
        if not ModelPrice.objects.filter(provider=launch.DEFAULT_PROVIDER, model=model).exists():
            ModelPrice.objects.create(provider=launch.DEFAULT_PROVIDER, model=model, input_per_mtok=p["input"],
                                      output_per_mtok=p["output"], batch_discount=p["batch_discount"])
