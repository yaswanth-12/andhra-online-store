from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from .models import Post


def post_list(request):
    posts = Post.objects.filter(published_at__lte=timezone.now())
    return render(request, "content/list.html", {"posts": posts})


def post_detail(request, slug):
    post = get_object_or_404(Post, slug=slug, published_at__lte=timezone.now())
    return render(request, "content/detail.html", {"post": post, "products": post.products.visible()})
