package com.hindimovies.app.ui.components

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.AnimatedVisibilityScope
import androidx.compose.animation.EnterTransition
import androidx.compose.animation.ExitTransition
import androidx.compose.animation.core.MutableTransitionState
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.lazy.LazyItemScope
import androidx.compose.foundation.lazy.grid.LazyGridItemScope
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier

/**
 * Compose BOM 2024.06 exposes [animateItemPlacement], not `animateItem`.
 * These wrappers keep lazy-item placement animation on that foundation version.
 * Call them as `animateItem()` inside a lazy item or grid scope.
 */
@OptIn(ExperimentalFoundationApi::class)
fun LazyItemScope.animateItem(): Modifier = Modifier.animateItemPlacement()

@OptIn(ExperimentalFoundationApi::class)
fun LazyGridItemScope.animateItem(): Modifier = Modifier.animateItemPlacement()

/**
 * Top-level [AnimatedVisibility] overloads. Calling the animation API from a
 * [androidx.compose.foundation.layout.ColumnScope] makes Kotlin 2.0 pick the
 * ColumnScope overload and then reject it ("implicit receiver"). These
 * functions are not column extensions, so the plain overload is used and the
 * enter/exit behavior stays the same.
 */
@Composable
fun AppAnimatedVisibility(
    visible: Boolean,
    modifier: Modifier = Modifier,
    enter: EnterTransition = fadeIn() + expandVertically(),
    exit: ExitTransition = fadeOut() + shrinkVertically(),
    content: @Composable AnimatedVisibilityScope.() -> Unit
) {
    AnimatedVisibility(
        visible = visible,
        modifier = modifier,
        enter = enter,
        exit = exit,
        content = content
    )
}

@Composable
fun AppAnimatedVisibility(
    visibleState: MutableTransitionState<Boolean>,
    modifier: Modifier = Modifier,
    enter: EnterTransition = fadeIn() + expandVertically(),
    exit: ExitTransition = fadeOut() + shrinkVertically(),
    content: @Composable AnimatedVisibilityScope.() -> Unit
) {
    AnimatedVisibility(
        visibleState = visibleState,
        modifier = modifier,
        enter = enter,
        exit = exit,
        content = content
    )
}
